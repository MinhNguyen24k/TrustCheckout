"""Readiness checks.

The database check returns ``(ok: bool, detail: str)``; the Redis
check returns ``(status: str, detail: str)`` with status one of
``ok`` / ``down`` / ``disabled`` (batch 26.73). Neither ever raises:
a failed dependency must make the endpoint report ``degraded``,
never crash it. Redis is only the RQ queue for the full Playwright
audit worker, so a blank ``REDIS_URL`` is ``disabled`` — an
environment that deliberately runs no worker (the Render demo) is
not degraded, while a configured-but-unreachable Redis still is.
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


async def check_redis(settings: Settings) -> tuple[str, str]:
    """``("ok"|"down"|"disabled", detail)`` for the audit queue.

    ``disabled`` when ``REDIS_URL`` is blank: no audit worker is
    enabled here, so there is nothing to ping and nothing is broken.
    """
    if not settings.redis_url:
        return "disabled", ""
    try:
        ok = await asyncio.wait_for(ping_redis(settings), timeout=2.0)
        return ("ok", "") if ok else ("down", "ping returned false")
    except Exception as exc:  # noqa: BLE001 — health must not raise
        return "down", f"{type(exc).__name__}: {exc}"


def overall_status(db_ok: bool, redis_status: str) -> str:
    """One rule for public and admin health: degraded only when the
    database is down or a CONFIGURED Redis is unreachable."""
    return "ok" if db_ok and redis_status != "down" else "degraded"
