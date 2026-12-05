"""Auth integration tests for S3 operations-intelligence-service."""
import uuid

from httpx import AsyncClient
from unittest.mock import AsyncMock

from app.main import app
from app.database import get_db


async def test_no_token_returns_401(client: AsyncClient):
    resp = await client.get(f"/analytics/machines/{uuid.uuid4()}/status")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHORIZED"


async def test_invalid_token_returns_401(client: AsyncClient):
    resp = await client.get(
        f"/analytics/machines/{uuid.uuid4()}/status",
        headers={"Authorization": "Bearer bad.token.x"},
    )
    assert resp.status_code == 401


async def test_viewer_passes_auth_check(client: AsyncClient, viewer_headers: dict):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(
            f"/analytics/machines/{uuid.uuid4()}/status",
            headers=viewer_headers,
        )
        # 404 = auth passed, machine not found — acceptable; NOT 401/403
        assert resp.status_code not in (401, 403)
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_structured_error_has_required_fields(client: AsyncClient):
    resp = await client.get(f"/analytics/machines/{uuid.uuid4()}/status")
    body = resp.json()
    assert set(body["error"].keys()) >= {"code", "message", "status", "request_id"}
