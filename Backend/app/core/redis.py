"""Redis client factory (redis.asyncio)."""

from __future__ import annotations

import redis.asyncio as redis

from app.core.config import Settings


def get_redis_client(settings: Settings) -> redis.Redis:
    return redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2.0)


async def ping_redis(settings: Settings) -> bool:
    client = get_redis_client(settings)
    try:
        return bool(await client.ping())
    finally:
        await client.aclose()
