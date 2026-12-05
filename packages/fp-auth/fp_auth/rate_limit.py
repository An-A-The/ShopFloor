"""Per-user Redis-backed rate limiter as a FastAPI dependency factory.

If REDIS_URL is not set or Redis is unreachable, the check passes silently —
NGINX IP-level limits remain the last line of defence.
"""
import os

from fastapi import Depends, HTTPException

try:
    import redis.asyncio as aioredis
    _REDIS_AVAILABLE = True
except ImportError:
    _REDIS_AVAILABLE = False

_client: "aioredis.Redis | None" = None


def _get_redis() -> "aioredis.Redis | None":
    global _client
    if not _REDIS_AVAILABLE:
        return None
    url = os.environ.get("REDIS_URL")
    if url and _client is None:
        _client = aioredis.from_url(url, decode_responses=True)
    return _client


def rate_limit(limit: int, window_seconds: int = 60, category: str = "default"):
    """Return a FastAPI dependency that enforces per-user fixed-window rate limits.

    Key pattern: ``rl:{user.sub}:{category}``
    On Redis failure the request passes through (graceful degradation).
    """
    from fp_auth.jwt import get_current_user

    async def _dep(user=Depends(get_current_user)):
        r = _get_redis()
        if r is None:
            return
        key = f"rl:{user.sub}:{category}"
        try:
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, window_seconds)
            if count > limit:
                ttl = await r.ttl(key)
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded",
                    headers={"Retry-After": str(max(ttl, 1))},
                )
        except HTTPException:
            raise
        except Exception:
            pass

    return Depends(_dep)
