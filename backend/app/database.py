"""SQLite database engine, table initialization, and session dependency."""

from collections.abc import Generator
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings


def _build_engine(database_url: str) -> Engine:
    connect_args = (
        {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    )
    return create_engine(database_url, echo=False, connect_args=connect_args)


engine: Engine = _build_engine(settings.DATABASE_URL)


def configure_engine(database_url: str) -> Engine:
    """Rebind module engine (used by isolated test fixtures)."""
    global engine
    engine = _build_engine(database_url)
    return engine


def create_db_and_tables() -> None:
    """Create all SQLModel tables if they do not exist."""
    import app.models  # noqa: F401  Ensure table metadata is registered

    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """Yield a scoped SQLModel database session."""
    with Session(engine) as session:
        yield session
