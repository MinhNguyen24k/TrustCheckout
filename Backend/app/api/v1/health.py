"""Readiness checks.

Each check returns ``(ok: bool, detail: str)`` and never raises: a failed
dependency must make the endpoint report ``degraded``, never crash it.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import text

from app.core.config import Settings
from app.core.database import get_engine
from app.core.redis import ping_redis


async def check_database(settings: Settings) -> tuple[bool, str]:
    try:
        engine = get_engine(settings)
        async with engine.connect() as conn:
            await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=2.0)
        return True, "ok"
    except Exception as exc:  # noqa: BLE001 — health must not raise
        return False, f"{type(exc).__name__}: {exc}"


async def check_redis(settings: Settings) -> tuple[bool, str]:
    try:
        ok = await asyncio.wait_for(ping_redis(settings), timeout=2.0)
        return (True, "ok") if ok else (False, "ping returned false")
    except Exception as exc:  # noqa: BLE001 — health must not raise
        return False, f"{type(exc).__name__}: {exc}"
