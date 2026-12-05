"""Auth integration tests for S5 alert-notification-service."""
import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, MagicMock

from app.main import app
from app.database import get_db


async def test_no_token_returns_401(client: AsyncClient):
    resp = await client.get("/alert-rules")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHORIZED"


async def test_invalid_token_returns_401(client: AsyncClient):
    resp = await client.get("/alert-rules", headers={"Authorization": "Bearer bad.token"})
    assert resp.status_code == 401


async def test_viewer_read_passes_auth(client: AsyncClient, viewer_headers: dict):
    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value = MagicMock(all=MagicMock(return_value=[]))
    mock_session.execute = AsyncMock(return_value=mock_result)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get("/alert-rules", headers=viewer_headers)
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_viewer_cannot_create_alert_rule(client: AsyncClient, viewer_headers: dict):
    resp = await client.post(
        "/alert-rules",
        json={"name": "Test", "event_type": "machine.state.changed", "is_active": True},
        headers=viewer_headers,
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"


async def test_admin_can_create_alert_rule(client: AsyncClient, admin_headers: dict):
    import uuid
    from datetime import datetime, timezone

    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()

    now = datetime.now(timezone.utc)
    rule_id = uuid.uuid4()

    async def fake_refresh(obj):
        obj.id = rule_id
        obj.created_at = now
        obj.updated_at = now

    mock_session.refresh = fake_refresh

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            "/alert-rules",
            json={
                "name": "My Rule",
                "event_type": "machine.state.changed",
                "webhook_url": "https://example.com/hook",
                "is_active": True,
            },
            headers=admin_headers,
        )
        assert resp.status_code == 201
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_structured_error_has_required_fields(client: AsyncClient):
    resp = await client.get("/alert-rules")
    body = resp.json()
    assert set(body["error"].keys()) >= {"code", "message", "status", "request_id"}
