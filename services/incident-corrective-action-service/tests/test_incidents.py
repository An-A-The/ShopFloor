"""Tests for S4 incident management API."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.database import get_db


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def test_liveness(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200


def _mock_incident(incident_id=None, status="OPEN"):
    from app.models.incident import Incident
    now = datetime.now(timezone.utc)
    inc = MagicMock(spec=Incident)
    inc.id = incident_id or uuid.uuid4()
    inc.idempotency_key = "test-event-id:production-machine-service"
    inc.source_event_id = "test-event-id"
    inc.source_service = "production-machine-service"
    inc.incident_type = "MACHINE_DOWNTIME"
    inc.title = "Machine downtime: MECH-001"
    inc.description = "Machine stopped"
    inc.severity = "MINOR"
    inc.status = status
    inc.machine_id = uuid.uuid4()
    inc.line_id = uuid.uuid4()
    inc.plant_id = uuid.uuid4()
    inc.assigned_to = None
    inc.opened_at = now
    inc.resolved_at = None
    inc.closed_at = None
    inc.created_at = now
    inc.updated_at = now
    return inc


async def test_get_incident_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/incidents/{uuid.uuid4()}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_get_incident_found(client: AsyncClient):
    inc = _mock_incident()

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=inc)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/incidents/{inc.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "OPEN"
        assert data["incident_type"] == "MACHINE_DOWNTIME"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_transition_incident_valid(client: AsyncClient):
    inc = _mock_incident()

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=inc)
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()

    async def fake_refresh(obj):
        pass

    mock_session.refresh = fake_refresh

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/incidents/{inc.id}/transition",
            json={"target_status": "INVESTIGATING", "actor": "ops-engineer"},
        )
        assert resp.status_code == 200
        # incident.status was mutated
        assert inc.status == "INVESTIGATING"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_transition_incident_invalid(client: AsyncClient):
    inc = _mock_incident(status="CLOSED")

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=inc)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/incidents/{inc.id}/transition",
            json={"target_status": "OPEN"},
        )
        assert resp.status_code == 422
        assert "Cannot transition" in resp.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_add_corrective_action_to_closed_incident(client: AsyncClient):
    inc = _mock_incident(status="CLOSED")

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=inc)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/incidents/{inc.id}/corrective-actions",
            json={"action_type": "REPAIR", "description": "Fix the machine"},
        )
        assert resp.status_code == 409
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_assign_incident(client: AsyncClient):
    inc = _mock_incident()

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=inc)
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()
    mock_session.refresh = AsyncMock(return_value=None)

    async def fake_refresh(obj):
        pass

    mock_session.refresh = fake_refresh

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/incidents/{inc.id}/assign",
            json={"assigned_to": "john.doe", "actor": "manager"},
        )
        assert resp.status_code == 200
        assert inc.assigned_to == "john.doe"
    finally:
        app.dependency_overrides.pop(get_db, None)


# ── Handler unit tests ────────────────────────────────────────────────────────

async def test_incident_handler_idempotency():
    """handle_machine_downtime_started must be idempotent: calling twice with same event_id
    inserts only one row into processed_events (second call returns early)."""
    from app.messaging.handlers import handle_machine_downtime_started

    machine_id = uuid.uuid4()
    event_id = str(uuid.uuid4())
    envelope = {
        "event_id": event_id,
        "event_type": "machine.downtime.started",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "source_service": "production-machine-service",
        "payload": {
            "machine_id": str(machine_id),
            "line_id": str(uuid.uuid4()),
            "plant_id": str(uuid.uuid4()),
            "downtime_reason_code": "MECH-001",
            "downtime_category": "MECHANICAL",
            "event_time": datetime.now(timezone.utc).isoformat(),
        },
    }

    # First call: rowcount=1 → new event processed
    mock_result_first = MagicMock()
    mock_result_first.rowcount = 1
    # Second call: rowcount=0 → duplicate
    mock_result_duplicate = MagicMock()
    mock_result_duplicate.rowcount = 0

    mock_incident_result = MagicMock()
    mock_incident_result.rowcount = 1

    call_count = 0

    async def mock_execute(stmt, *a, **kw):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return mock_result_first
        elif call_count == 2:
            return mock_incident_result
        # Third call (second invocation's idempotency guard) → duplicate
        return mock_result_duplicate

    session = AsyncMock()
    session.execute = mock_execute

    await handle_machine_downtime_started(session, envelope)
    await handle_machine_downtime_started(session, envelope)

    # Second invocation returns early after the idempotency guard fires
    # Total execute calls: 2 (guard + insert) + 1 (guard only) = 3
    assert call_count == 3


async def test_nc_handler_creates_quality_nc_incident():
    from app.messaging.handlers import handle_quality_nonconformance_raised

    nc_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())
    envelope = {
        "event_id": event_id,
        "event_type": "quality.nonconformance.raised",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "source_service": "quality-inspection-service",
        "payload": {
            "nc_id": nc_id,
            "machine_id": str(uuid.uuid4()),
            "line_id": str(uuid.uuid4()),
            "plant_id": str(uuid.uuid4()),
            "defect_code": "DIM-001",
            "severity": "CRITICAL",
            "quantity_affected": 5,
        },
    }

    inserted_values = {}

    guard_result = MagicMock()
    guard_result.rowcount = 1

    incident_result = MagicMock()
    incident_result.rowcount = 1

    call_count = 0

    async def mock_execute(stmt, *a, **kw):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return guard_result
        return incident_result

    session = AsyncMock()
    session.execute = mock_execute

    await handle_quality_nonconformance_raised(session, envelope)

    # Both guard INSERT and incident INSERT should have been called
    assert call_count == 2
