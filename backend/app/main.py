"""KavachWA FastAPI application entrypoint."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import create_db_and_tables
from app.routers import agent_tools, dashboard, webhooks


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure SQLite tables exist on server startup."""
    create_db_and_tables()
    yield


app = FastAPI(
    title="KavachWA API",
    description="COD RTO Shield & Fake-NDR Rescue Backend (Track 02 / Track 03)",
    version="1.1.0",
    lifespan=lifespan,
)

_allowed_origins = [
    origin.strip()
    for origin in (settings.ALLOWED_ORIGINS or "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins or ["http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(webhooks.router)
app.include_router(agent_tools.router)
app.include_router(dashboard.router)
