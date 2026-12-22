"""SQLite database engine, table initialization, additive migration, and session dependency."""

from collections.abc import Generator
from sqlalchemy import inspect, text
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


def _sql_literal(value: object) -> str | None:
    """Render a scalar Python default as a SQL literal, or None if not scalar."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    return None


def _add_missing_columns(target: Engine) -> list[str]:
    """Add columns introduced after a database file was created (SQLite ADD COLUMN only)."""
    added: list[str] = []
    inspector = inspect(target)
    existing_tables = set(inspector.get_table_names())
    with target.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            present = {col["name"] for col in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present:
                    continue
                col_type = column.type.compile(dialect=target.dialect)
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}'
                default = getattr(column.default, "arg", None)
                literal = None if callable(default) else _sql_literal(default)
                if literal is not None:
                    ddl += f" DEFAULT {literal}"
                conn.execute(text(ddl))
                added.append(f"{table.name}.{column.name}")
    return added


def create_db_and_tables() -> None:
    """Create all SQLModel tables and add any columns missing from older files."""
    import app.models  # noqa: F401  Ensure table metadata is registered

    SQLModel.metadata.create_all(engine)
    if engine.dialect.name == "sqlite":
        _add_missing_columns(engine)


def get_session() -> Generator[Session, None, None]:
    """Yield a scoped SQLModel database session."""
    with Session(engine) as session:
        yield session
