"""SQLAlchemy 2 async engine / session.

Phase 1: infrastructure only. No business tables exist yet; the engine is
used by the /api/v1/health database check (``SELECT 1``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings

_engine = None
_session_factory = None


def get_engine(settings: Settings):
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
    return _engine


def get_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(settings), class_=AsyncSession, expire_on_commit=False
        )
    return _session_factory


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency. Phase 2 services use this for real queries.

    NOTE: this function deliberately takes no parameters. An earlier
    version accepted ``settings`` as a plain parameter, and FastAPI
    treated it as a body field of every endpoint using ``get_db``,
    which made request bodies require a ``{"payload": ...}`` wrapper.
    Settings are read inside, via ``get_settings()``.
    """
    factory = get_session_factory(get_settings())
    async with factory() as session:
        yield session
