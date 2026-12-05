"""Auth integration tests for S1 production-machine-service."""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient

from app.main import app
from app.database import get_db


def _mock_line():
    from app.models.production import ProductionLine
    now = datetime.now(timezone.utc)
    line = MagicMock(spec=ProductionLine)
    line.id = uuid.uuid4()
    line.plant_id = uuid.uuid4()
    line.name = "Line A"
    line.description = None
    line.status = "ACTIVE"
    line.ideal_cycle_time_seconds = 30
    line.created_at = now
    line.updated_at = now
    return line


async def test_no_token_returns_401(client: AsyncClient):
    resp = await client.get("/production-lines")
    assert resp.status_code == 401
    body = resp.json()
    assert "error" in body
    assert body["error"]["status"] == 401
    assert body["error"]["code"] == "UNAUTHORIZED"


async def test_invalid_token_returns_401(client: AsyncClient):
    resp = await client.get("/production-lines", headers={"Authorization": "Bearer invalid.token"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"


async def test_viewer_read_returns_200(client: AsyncClient, viewer_headers: dict):
    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar.return_value = 0
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = []
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_result.scalars.return_value = mock_scalars

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get("/production-lines", headers=viewer_headers)
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_viewer_write_returns_403(client: AsyncClient, viewer_headers: dict):
    resp = await client.post(
        "/production-lines",
        json={"plant_id": str(uuid.uuid4()), "name": "New Line"},
        headers=viewer_headers,
    )
    assert resp.status_code == 403
    body = resp.json()
    assert body["error"]["code"] == "FORBIDDEN"


async def test_operator_write_passes_auth(client: AsyncClient, operator_headers: dict):
    plant_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()

    line = _mock_line()
    line.plant_id = plant_id

    async def fake_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = now
        obj.updated_at = now

    mock_session.refresh = fake_refresh

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            "/production-lines",
            json={"plant_id": str(plant_id), "name": "Line A", "ideal_cycle_time_seconds": 30},
            headers=operator_headers,
        )
        assert resp.status_code == 201
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_error_response_has_structured_format(client: AsyncClient):
    resp = await client.get("/production-lines")
    assert resp.status_code == 401
    body = resp.json()
    assert set(body["error"].keys()) >= {"code", "message", "status", "request_id"}
