"""Auth integration tests for S2 quality-inspection-service."""
import uuid

import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, MagicMock

from app.main import app
from app.database import get_db


async def test_no_token_returns_401(client: AsyncClient):
    resp = await client.get("/inspection-batches")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHORIZED"


async def test_invalid_token_returns_401(client: AsyncClient):
    resp = await client.get("/inspection-batches", headers={"Authorization": "Bearer bad.token.x"})
    assert resp.status_code == 401


async def test_viewer_read_passes_auth(client: AsyncClient, viewer_headers: dict):
    mock_session = AsyncMock()
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    list_result = MagicMock()
    list_result.scalars.return_value = MagicMock(all=MagicMock(return_value=[]))
    mock_session.execute = AsyncMock(side_effect=[count_result, list_result])

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get("/inspection-batches", headers=viewer_headers)
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_viewer_write_returns_403(client: AsyncClient, viewer_headers: dict):
    resp = await client.post(
        "/inspection-batches",
        json={
            "work_order_id": str(uuid.uuid4()),
            "machine_id": str(uuid.uuid4()),
            "line_id": str(uuid.uuid4()),
            "plant_id": str(uuid.uuid4()),
        },
        headers=viewer_headers,
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"


async def test_structured_error_has_required_fields(client: AsyncClient):
    resp = await client.get("/inspection-batches")
    body = resp.json()
    assert set(body["error"].keys()) >= {"code", "message", "status", "request_id"}
