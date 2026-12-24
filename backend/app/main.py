"""KavachWA FastAPI application entrypoint."""

import asyncio
from contextlib import asynccontextmanager, suppress
import hmac
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from app import database
from app.config import is_live_mode, settings, validate_production_secrets
from app.database import create_db_and_tables
from app.models import Order
from app.routers import agent_tools, dashboard, simulator, webhooks
from app.services.followups import recover_stuck_followups, scheduler_loop

logger = logging.getLogger(__name__)


async def _maybe_auto_seed_demo() -> bool:
    """Seed the 5 scripted demo scenes once when running an empty mock demo DB."""
    if (
        (settings.APP_ENV or "").strip().lower() != "demo"
        or not settings.AUTO_SEED_DEMO_ON_STARTUP
        or is_live_mode(settings)
    ):
        return False
    with Session(database.engine) as session:
        if session.exec(select(Order).limit(1)).first() is not None:
            return False
    try:
        await simulator.run_scenes(list(simulator.SCENES), reset=False, pace=0.0)
        logger.info("Auto-seeded %d demo scenes for empty demo database.", len(simulator.SCENES))
        return True
    except Exception:
        logger.exception("Auto-seed demo scenes failed; continuing with empty database.")
        return False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate live secrets, create tables, recover crashed claims, seed demo, run scheduler."""
    validate_production_secrets(settings)
    create_db_and_tables()
    recover_stuck_followups()
    await _maybe_auto_seed_demo()
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler_loop(stop)) if settings.FOLLOWUP_SCHEDULER_ENABLED else None
    try:
        yield
    finally:
        stop.set()
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="KavachWA API",
    description=(
        "COD RTO Shield and fake-NDR rescue on Kipps.AI WhatsApp + Voice. "
        "Track 02 (Support & Escalation) with Track 03 (Growth) synergy."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

_allowed_origins = [o.strip() for o in (settings.ALLOWED_ORIGINS or "").split(",") if o.strip()]

@app.middleware("http")
async def guard_dashboard_writes(request, call_next):
    """Keep a public deployment read-only unless the admin token is supplied."""
    token = get_settings_token()
    if (
        token
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and request.url.path.startswith(("/api/v1/dashboard", "/api/v1/simulator"))
    ):
        supplied = request.headers.get("x-admin-token", "")
        if not hmac.compare_digest(supplied.encode(), token.encode()):
            return JSONResponse({"detail": "Admin token required"}, status_code=401)
    return await call_next(request)


def get_settings_token() -> str:
    from app.config import settings
    return settings.KAVACH_ADMIN_TOKEN.strip()


app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins or ["http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(webhooks.router)
app.include_router(agent_tools.router)
app.include_router(dashboard.router)
app.include_router(simulator.router)
