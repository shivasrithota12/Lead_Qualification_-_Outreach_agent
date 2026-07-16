"""
SQLAlchemy engine and session factory.

Usage via FastAPI dependency (preferred):
    from app.core.deps import get_db

Direct usage in scripts / tests:
    from app.database.session import SessionLocal, engine
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database.base import Base  # re-export so callers can do: from app.database.session import Base

__all__ = ["engine", "SessionLocal", "Base"]

# ── Engine ────────────────────────────────────────────────────────────────────
engine_kwargs = {
    "pool_pre_ping": True,   # keeps connections healthy after idle periods
    "echo": settings.DEBUG,  # logs SQL when DEBUG=True
}
if settings.DATABASE_URL.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    **engine_kwargs,
)

# ── Session factory ───────────────────────────────────────────────────────────
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
)
