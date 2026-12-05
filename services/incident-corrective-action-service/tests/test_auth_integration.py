"""Auth integration tests for S4 incident-corrective-action-service."""
import uuid

import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, MagicMock

from app.main import app
from app.database import get_db


async def test_no_token_returns_401(client: AsyncClient):
    resp = await client.get("/incidents")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHORIZED"


async def test_invalid_token_returns_401(client: AsyncClient):
    resp = await client.get("/incidents", headers={"Authorization": "Bearer invalid.token"})
    assert resp.status_code == 401


async def test_viewer_read_passes_auth(client: AsyncClient, viewer_headers: dict):
    from sqlalchemy import func

    count_mock = MagicMock()
    count_mock.scalar.return_value = 0
    list_mock = MagicMock()
    list_mock.scalars.return_value = MagicMock(all=MagicMock(return_value=[]))
    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(side_effect=[count_mock, list_mock])

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get("/incidents", headers=viewer_headers)
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_viewer_write_returns_403(client: AsyncClient, viewer_headers: dict):
    resp = await client.post(
        f"/incidents/{uuid.uuid4()}/transition",
        json={"target_status": "RESOLVED"},
        headers=viewer_headers,
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"


async def test_operator_write_passes_auth(client: AsyncClient, operator_headers: dict):
    incident_id = uuid.uuid4()
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/incidents/{incident_id}/transition",
            json={"target_status": "RESOLVED"},
            headers=operator_headers,
        )
        # 404 means auth passed — no incident found, but NOT a 403
        assert resp.status_code not in (401, 403)
    finally:
        app.dependency_overrides.pop(get_db, None)
