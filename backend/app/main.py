"""KavachWA FastAPI application entrypoint."""

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import create_db_and_tables
from app.routers import agent_tools, dashboard, simulator, webhooks
from app.services.followups import scheduler_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create tables, then run the follow-up scheduler for the app's lifetime."""
    create_db_and_tables()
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins or ["http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(webhooks.router)
app.include_router(agent_tools.router)
app.include_router(dashboard.router)
app.include_router(simulator.router)
