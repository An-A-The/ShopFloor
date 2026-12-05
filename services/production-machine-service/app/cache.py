"""Lightweight Redis cache helpers for production-machine-service.

If REDIS_URL is unset or Redis is unreachable, all operations are no-ops and
callers fall through to the database. No failed responses are cached.
"""
import json
from typing import Any

import redis.asyncio as aioredis

from app.config import settings

_client: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis | None:
    global _client
    if settings.redis_url and _client is None:
        _client = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _client


async def cache_get(key: str) -> Any | None:
    r = get_redis()
    if r is None:
        return None
    try:
        raw = await r.get(key)
        return json.loads(raw) if raw else None
    except Exception:
        return None


async def cache_set(key: str, value: Any, ttl: int) -> None:
    r = get_redis()
    if r is None:
        return
    try:
        await r.setex(key, ttl, json.dumps(value))
    except Exception:
        pass


async def cache_del(*keys: str) -> None:
    r = get_redis()
    if r is None:
        return
    try:
        await r.delete(*keys)
    except Exception:
        pass
