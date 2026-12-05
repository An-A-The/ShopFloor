"""Cache integration tests for production-machine-service."""
import uuid
import datetime
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock, patch

from app.main import app
from app.database import get_db
from fp_auth.jwt import create_access_token

_VIEWER_SCOPES = [
    "production:read", "quality:read", "intelligence:read",
    "incidents:read", "alerts:read",
]
_ADMIN_SCOPES = _VIEWER_SCOPES + [
    "production:write", "quality:write", "incidents:write",
    "alerts:manage", "users:manage", "system:configure",
]


@pytest.fixture
def viewer_headers() -> dict:
    token = create_access_token(
        {"sub": "v-id", "email": "v@test.local", "role": "viewer", "scopes": _VIEWER_SCOPES}
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers() -> dict:
    token = create_access_token(
        {"sub": "a-id", "email": "a@test.local", "role": "admin", "scopes": _ADMIN_SCOPES}
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


def _mock_db_empty_lines():
    """Mock DB session that returns zero production lines."""
    mock_session = AsyncMock()
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    rows_result = MagicMock()
    rows_result.scalars.return_value.all.return_value = []
    mock_session.execute = AsyncMock(side_effect=[count_result, rows_result])

    async def override():
        yield mock_session

    return override


async def test_production_lines_first_request_is_cache_miss(
    client: AsyncClient, viewer_headers: dict
):
    """First request with no cache entry returns X-Cache: MISS."""
    app.dependency_overrides[get_db] = _mock_db_empty_lines()
    # Patch names as imported in production.py
    with patch("app.api.production.cache_get", AsyncMock(return_value=None)), \
         patch("app.api.production.cache_set", AsyncMock()):
        resp = await client.get("/production-lines", headers=viewer_headers)
    app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    assert resp.headers.get("X-Cache") == "MISS"


async def test_production_lines_second_request_is_cache_hit(
    client: AsyncClient, viewer_headers: dict
):
    """When cache_get returns a payload the response has X-Cache: HIT."""
    cached_payload = {"items": [], "total": 0, "page": 1, "page_size": 20}
    with patch("app.api.production.cache_get", AsyncMock(return_value=cached_payload)):
        resp = await client.get("/production-lines", headers=viewer_headers)

    assert resp.status_code == 200
    assert resp.headers.get("X-Cache") == "HIT"
    assert resp.json() == cached_payload


async def test_cache_invalidated_after_create_line(
    client: AsyncClient, admin_headers: dict
):
    """POST /production-lines calls cache_del with the list cache keys."""
    mock_session = AsyncMock()
    mock_session.add = AsyncMock()
    mock_session.commit = AsyncMock()

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.plant_id = uuid.uuid4()
        obj.name = "Line A"
        obj.description = None
        obj.status = "ACTIVE"
        obj.ideal_cycle_time_seconds = None
        obj.created_at = datetime.datetime.now(datetime.timezone.utc)
        obj.updated_at = datetime.datetime.now(datetime.timezone.utc)

    mock_session.refresh = fake_refresh

    async def override():
        yield mock_session

    app.dependency_overrides[get_db] = override
    with patch("app.api.production.cache_del", AsyncMock()) as mock_del:
        resp = await client.post(
            "/production-lines",
            json={"plant_id": str(uuid.uuid4()), "name": "Line A"},
            headers=admin_headers,
        )
    app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 201
    mock_del.assert_called_once()


async def test_cache_passthrough_when_redis_unavailable(
    client: AsyncClient, viewer_headers: dict
):
    """When Redis is unavailable (cache_get returns None), the endpoint still returns 200."""
    app.dependency_overrides[get_db] = _mock_db_empty_lines()
    # Simulate Redis down: cache_get returns None, cache_set is a no-op
    with patch("app.api.production.cache_get", AsyncMock(return_value=None)), \
         patch("app.api.production.cache_set", AsyncMock()):
        resp = await client.get("/production-lines", headers=viewer_headers)
    app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    assert resp.headers.get("X-Cache") == "MISS"
