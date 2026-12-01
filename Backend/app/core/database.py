"""Database engine / session / declarative base (Phase 2).

``create_engine`` is lazy: importing this module never opens a
connection, so importing the app without a running PostgreSQL is
fine. Tests override the ``get_db`` dependency with an in-memory
SQLite session instead of touching this engine.
"""

from collections.abc import Generator
from datetime import UTC, datetime

from sqlalchemy import DateTime, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Session, mapped_column, sessionmaker

from app.core.config import get_settings

settings = get_settings()


def ensure_aware(value: datetime) -> datetime:
    """Return an aware datetime. SQLite stores datetimes naive (it
    has no timestamptz), while PostgreSQL returns aware ones; expiry
    comparisons must work on both, so naive values are read as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Declarative base for all TrustCheckout models."""


class TimestampMixin:
    """created_at / updated_at (timestamptz), server-managed."""

    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
