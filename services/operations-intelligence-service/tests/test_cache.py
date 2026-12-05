"""Cache and rate-limit tests for operations-intelligence-service analytics endpoints."""
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock, patch

from app.main import app
from app.database import get_db
from fp_auth.jwt import create_access_token

_VIEWER = [
    "production:read", "quality:read", "intelligence:read",
    "incidents:read", "alerts:read",
]

_MACHINE_ID = uuid.uuid4()
_OEE_URL = (
    f"/analytics/machines/{_MACHINE_ID}/oee"
    "?from_time=2024-01-01T00:00:00Z"
    "&to_time=2024-01-02T00:00:00Z"
    "&planned_production_time_seconds=28800"
)


@pytest.fixture
def viewer_headers() -> dict:
    token = create_access_token(
        {"sub": "v-id", "email": "v@test.local", "role": "viewer", "scopes": _VIEWER}
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


def _mock_oee_db():
    """Mock DB session for OEE queries: returns 0 downtime and 0 production counts."""
    mock_session = AsyncMock()

    # First execute: downtime aggregate → scalar() returns 0.0
    dt_result = MagicMock()
    dt_result.scalar.return_value = 0.0

    # Second execute: production count aggregate → one() returns (0, 0)
    pc_result = MagicMock()
    pc_result.one.return_value = (0, 0)

    mock_session.execute = AsyncMock(side_effect=[dt_result, pc_result])

    async def override():
        yield mock_session

    return override


async def test_oee_first_call_cache_miss(client: AsyncClient, viewer_headers: dict):
    """OEE endpoint returns X-Cache: MISS when no cached value exists."""
    app.dependency_overrides[get_db] = _mock_oee_db()
    with patch("app.api.analytics.cache_get", AsyncMock(return_value=None)), \
         patch("app.api.analytics.cache_set", AsyncMock()), \
         patch("app.api.analytics.get_machine_ideal_cycle_time", AsyncMock(return_value=None)):
        resp = await client.get(_OEE_URL, headers=viewer_headers)
    app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    assert resp.headers.get("X-Cache") == "MISS"


async def test_oee_second_call_cache_hit(client: AsyncClient, viewer_headers: dict):
    """OEE endpoint returns X-Cache: HIT when cached payload is present."""
    cached_payload = {
        "machine_id": str(_MACHINE_ID),
        "line_id": None,
        "from_time": "2024-01-01T00:00:00Z",
        "to_time": "2024-01-02T00:00:00Z",
        "planned_production_time_seconds": 28800,
        "total_downtime_seconds": 0,
        "run_time_seconds": 28800,
        "availability": None,
        "performance": None,
        "quality": None,
        "oee": None,
        "total_pieces": 0,
        "good_pieces": 0,
        "data_quality": "insufficient",
    }
    with patch("app.api.analytics.cache_get", AsyncMock(return_value=cached_payload)):
        resp = await client.get(_OEE_URL, headers=viewer_headers)

    assert resp.status_code == 200
    assert resp.headers.get("X-Cache") == "HIT"
    assert resp.json() == cached_payload


async def test_rate_limit_analytics_429_on_excess(client: AsyncClient, viewer_headers: dict):
    """Analytics rate limit raises 429 when counter exceeds the per-user limit."""
    mock_redis = AsyncMock()
    mock_redis.incr = AsyncMock(return_value=11)  # limit is 10
    mock_redis.expire = AsyncMock()
    mock_redis.ttl = AsyncMock(return_value=55)

    with patch("fp_auth.rate_limit._get_redis", return_value=mock_redis):
        resp = await client.get(_OEE_URL, headers=viewer_headers)

    assert resp.status_code == 429


async def test_rate_limit_analytics_retry_after_header(client: AsyncClient, viewer_headers: dict):
    """429 response includes a numeric Retry-After header."""
    mock_redis = AsyncMock()
    mock_redis.incr = AsyncMock(return_value=99)
    mock_redis.expire = AsyncMock()
    mock_redis.ttl = AsyncMock(return_value=42)

    with patch("fp_auth.rate_limit._get_redis", return_value=mock_redis):
        resp = await client.get(_OEE_URL, headers=viewer_headers)

    assert resp.status_code == 429
    assert resp.headers.get("retry-after") == "42"


async def test_cache_passthrough_redis_unavailable(client: AsyncClient, viewer_headers: dict):
    """When Redis is unavailable (cache_get returns None), the endpoint still returns 200."""
    app.dependency_overrides[get_db] = _mock_oee_db()
    with patch("app.api.analytics.cache_get", AsyncMock(return_value=None)), \
         patch("app.api.analytics.cache_set", AsyncMock()), \
         patch("app.api.analytics.get_machine_ideal_cycle_time", AsyncMock(return_value=None)):
        resp = await client.get(_OEE_URL, headers=viewer_headers)
    app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    assert resp.headers.get("X-Cache") == "MISS"
