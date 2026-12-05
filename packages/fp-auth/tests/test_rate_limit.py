"""Unit tests for fp_auth.rate_limit — per-user Redis-backed fixed-window limiter."""
import pytest
from unittest.mock import AsyncMock, patch

from fp_auth.models import TokenData
from fp_auth.rate_limit import rate_limit


def _make_user(sub: str = "user-1") -> TokenData:
    return TokenData(sub=sub, email=f"{sub}@test.local", role="viewer", scopes=[], jti="test-jti")


def _make_mock_redis(counter: int = 1, ttl_val: int = 60) -> AsyncMock:
    r = AsyncMock()
    r.incr = AsyncMock(return_value=counter)
    r.expire = AsyncMock()
    r.ttl = AsyncMock(return_value=ttl_val)
    return r


async def _call_dep(dep_obj, user: TokenData):
    """Extract and invoke the inner _dep callable from a Depends object."""
    _dep = dep_obj.dependency
    await _dep(user=user)


async def test_rate_limit_allows_requests_within_limit():
    mock_redis = _make_mock_redis(counter=3)
    dep = rate_limit(limit=5, window_seconds=60, category="test")
    with patch("fp_auth.rate_limit._get_redis", return_value=mock_redis):
        await _call_dep(dep, _make_user())


async def test_rate_limit_raises_429_when_exceeded():
    from fastapi import HTTPException

    mock_redis = _make_mock_redis(counter=6, ttl_val=55)
    dep = rate_limit(limit=5, window_seconds=60, category="test")
    with patch("fp_auth.rate_limit._get_redis", return_value=mock_redis):
        with pytest.raises(HTTPException) as exc_info:
            await _call_dep(dep, _make_user())
    assert exc_info.value.status_code == 429


async def test_429_has_retry_after_header():
    from fastapi import HTTPException

    mock_redis = _make_mock_redis(counter=10, ttl_val=42)
    dep = rate_limit(limit=5, window_seconds=60, category="test")
    with patch("fp_auth.rate_limit._get_redis", return_value=mock_redis):
        with pytest.raises(HTTPException) as exc_info:
            await _call_dep(dep, _make_user())
    assert "Retry-After" in exc_info.value.headers
    assert exc_info.value.headers["Retry-After"] == "42"


async def test_rate_limit_independent_per_user():
    """Two different users use independent Redis keys."""
    keys_seen: list[str] = []

    async def capture_incr(key: str) -> int:
        keys_seen.append(key)
        return 1

    mock_redis = _make_mock_redis()
    mock_redis.incr = AsyncMock(side_effect=capture_incr)

    dep = rate_limit(limit=5, window_seconds=60, category="mycat")
    with patch("fp_auth.rate_limit._get_redis", return_value=mock_redis):
        await _call_dep(dep, _make_user("alice"))
        await _call_dep(dep, _make_user("bob"))

    assert "rl:alice:mycat" in keys_seen
    assert "rl:bob:mycat" in keys_seen
    assert keys_seen[0] != keys_seen[1]


async def test_rate_limit_passes_when_redis_unavailable():
    """When _get_redis() returns None the dep passes silently."""
    dep = rate_limit(limit=1, window_seconds=60, category="test")
    with patch("fp_auth.rate_limit._get_redis", return_value=None):
        # Should NOT raise even though limit=1
        for _ in range(5):
            await _call_dep(dep, _make_user())
