"""KavachWA FastAPI application entrypoint."""

import asyncio
from contextlib import asynccontextmanager, suppress

import hmac

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings, validate_production_secrets
from app.database import create_db_and_tables
from app.routers import agent_tools, dashboard, simulator, webhooks
from app.services.followups import recover_stuck_followups, scheduler_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate live secrets, create tables, recover crashed claims, run scheduler."""
    validate_production_secrets(settings)
    create_db_and_tables()
    recover_stuck_followups()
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
