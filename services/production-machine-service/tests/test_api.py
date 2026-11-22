"""Integration-style tests for S1 REST API using ASGI client with mocked DB."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.database import get_db


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


# ── Health ────────────────────────────────────────────────────────────────────

async def test_liveness(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "alive"


# ── Production Lines ──────────────────────────────────────────────────────────

def _mock_line(line_id=None, plant_id=None, name="Line A"):
    from app.models.production import ProductionLine
    now = datetime.now(timezone.utc)
    line = MagicMock(spec=ProductionLine)
    line.id = line_id or uuid.uuid4()
    line.plant_id = plant_id or uuid.uuid4()
    line.name = name
    line.description = None
    line.status = "ACTIVE"
    line.ideal_cycle_time_seconds = 30
    line.created_at = now
    line.updated_at = now
    return line


async def test_create_production_line(client: AsyncClient):
    plant_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()

    async def fake_refresh(obj):
        # Simulate server defaults being populated after DB insert
        if not obj.id:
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
            json={
                "plant_id": str(plant_id),
                "name": "Line A",
                "ideal_cycle_time_seconds": 30,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "Line A"
        assert data["status"] == "ACTIVE"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_create_production_line_invalid_status(client: AsyncClient):
    plant_id = uuid.uuid4()
    resp = await client.post(
        "/production-lines",
        json={"plant_id": str(plant_id), "name": "X", "status": "UNKNOWN"},
    )
    assert resp.status_code == 422


async def test_get_production_line_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/production-lines/{uuid.uuid4()}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


# ── Machines ──────────────────────────────────────────────────────────────────

def _mock_machine(machine_id=None, line_id=None, plant_id=None):
    from app.models.production import Machine
    now = datetime.now(timezone.utc)
    m = MagicMock(spec=Machine)
    m.id = machine_id or uuid.uuid4()
    m.line_id = line_id or uuid.uuid4()
    m.plant_id = plant_id or uuid.uuid4()
    m.name = "CNC-01"
    m.machine_type = "CNC"
    m.serial_number = None
    m.status = "ACTIVE"
    m.ideal_cycle_time_seconds = None
    m.created_at = now
    m.updated_at = now
    return m


async def test_create_machine_line_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    from app.models.production import ProductionLine
    mock_session.get = AsyncMock(side_effect=lambda model, id: None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            "/machines",
            json={
                "line_id": str(uuid.uuid4()),
                "plant_id": str(uuid.uuid4()),
                "name": "CNC-01",
                "machine_type": "CNC",
            },
        )
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_get_machine_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/machines/{uuid.uuid4()}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


# ── Machine Events ────────────────────────────────────────────────────────────

async def test_ingest_machine_event_machine_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)
    mock_result = MagicMock()
    mock_result.scalar_one_or_none = MagicMock(return_value=None)
    mock_session.execute = AsyncMock(return_value=mock_result)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            "/machine-events",
            json={
                "machine_id": str(uuid.uuid4()),
                "line_id": str(uuid.uuid4()),
                "plant_id": str(uuid.uuid4()),
                "new_state": "RUNNING",
                "event_time": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_ingest_machine_event_invalid_state(client: AsyncClient):
    resp = await client.post(
        "/machine-events",
        json={
            "machine_id": str(uuid.uuid4()),
            "line_id": str(uuid.uuid4()),
            "plant_id": str(uuid.uuid4()),
            "new_state": "BROKEN",
            "event_time": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert resp.status_code == 422


async def test_ingest_downtime_code_on_running_rejected(client: AsyncClient):
    resp = await client.post(
        "/machine-events",
        json={
            "machine_id": str(uuid.uuid4()),
            "line_id": str(uuid.uuid4()),
            "plant_id": str(uuid.uuid4()),
            "new_state": "RUNNING",
            "event_time": datetime.now(timezone.utc).isoformat(),
            "downtime_reason_code": "MECH-001",
        },
    )
    assert resp.status_code == 422


# ── REQ2: idempotency — duplicate event_id returns current state (rowcount=0) ─

async def test_ingest_duplicate_event_id_returns_idempotent_response(client: AsyncClient):
    """When ON CONFLICT DO NOTHING fires (rowcount=0), handler returns current state
    without mutating machine_states or opening/closing downtime."""
    from app.models.production import Machine
    from app.models.machine_event import MachineState

    machine_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    mock_machine = MagicMock(spec=Machine)
    mock_machine.id = machine_id

    mock_state = MagicMock(spec=MachineState)
    mock_state.machine_id = machine_id
    mock_state.current_state = "RUNNING"
    mock_state.last_applied_event_id = uuid.uuid4()
    mock_state.last_applied_event_time = now
    mock_state.last_applied_event_created_at = now
    mock_state.state_entered_at = now

    # Simulate rowcount=0 (conflict — event already exists)
    conflict_result = MagicMock()
    conflict_result.rowcount = 0

    state_result = MagicMock()
    state_result.scalar_one_or_none = MagicMock(return_value=mock_state)

    call_count = 0

    async def mock_execute(stmt, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First execute: SELECT MachineState FOR UPDATE
            return state_result
        # Second execute: INSERT machine_events ON CONFLICT DO NOTHING → 0 rows
        return conflict_result

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=mock_machine)
    mock_session.execute = mock_execute
    mock_session.commit = AsyncMock()

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        event_id = uuid.uuid4()
        resp = await client.post(
            "/machine-events",
            json={
                "event_id": str(event_id),
                "machine_id": str(machine_id),
                "line_id": str(uuid.uuid4()),
                "plant_id": str(uuid.uuid4()),
                "new_state": "FAULT",
                "event_time": now.isoformat(),
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["event_id"] == str(event_id)
        assert data["current_state"] == "RUNNING"  # unchanged — stale/duplicate
        assert data["downtime_period_opened"] is False
        assert data["downtime_period_closed"] is False
        # commit should still be called (releases the FOR UPDATE lock)
        mock_session.commit.assert_called_once()
    finally:
        app.dependency_overrides.pop(get_db, None)


# ── REQ3: stale ordering — event persisted but state/downtime untouched ───────

async def test_stale_event_does_not_update_state(client: AsyncClient):
    """An event with an older event_time must still insert into machine_events
    (rowcount=1) but must not alter machine_states, downtime, or outbox."""
    from app.models.production import Machine
    from app.models.machine_event import MachineState

    machine_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    # Stored state has event at T+10; incoming event is at T+5 (stale)
    from datetime import timedelta
    later_time = now + timedelta(seconds=10)
    earlier_time = now

    mock_machine = MagicMock(spec=Machine)
    mock_machine.id = machine_id

    mock_state = MagicMock(spec=MachineState)
    mock_state.machine_id = machine_id
    mock_state.current_state = "RUNNING"
    mock_state.last_applied_event_id = uuid.uuid4()
    mock_state.last_applied_event_time = later_time
    mock_state.last_applied_event_created_at = later_time
    mock_state.state_entered_at = later_time

    # rowcount=1 — the stale event IS inserted as a raw record
    insert_result = MagicMock()
    insert_result.rowcount = 1

    state_result = MagicMock()
    state_result.scalar_one_or_none = MagicMock(return_value=mock_state)

    call_count = 0

    async def mock_execute(stmt, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return state_result
        return insert_result

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=mock_machine)
    mock_session.execute = mock_execute
    mock_session.commit = AsyncMock()

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            "/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(uuid.uuid4()),
                "plant_id": str(uuid.uuid4()),
                "new_state": "FAULT",
                "event_time": earlier_time.isoformat(),  # stale — earlier than stored
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        # Current state unchanged — not updated by stale event
        assert data["current_state"] == "RUNNING"
        assert data["downtime_period_opened"] is False
        assert data["downtime_period_closed"] is False
        # MachineState.current_state must NOT have been mutated
        assert mock_state.current_state == "RUNNING"
        mock_session.commit.assert_called_once()
    finally:
        app.dependency_overrides.pop(get_db, None)


# ── _is_newer unit tests ──────────────────────────────────────────────────────

def test_is_newer_no_prior_state():
    from app.api.machine_events import _is_newer
    from app.schemas import MachineStateEventCreate
    from app.models.machine_event import MachineState
    now = datetime.now(timezone.utc)
    incoming = MachineStateEventCreate(
        machine_id=uuid.uuid4(), line_id=uuid.uuid4(), plant_id=uuid.uuid4(),
        new_state="RUNNING", event_time=now,
    )
    state = MagicMock(spec=MachineState)
    state.last_applied_event_time = None
    assert _is_newer(incoming, state, now) is True


def test_is_newer_later_event_time():
    from app.api.machine_events import _is_newer
    from app.schemas import MachineStateEventCreate
    from app.models.machine_event import MachineState
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    state = MagicMock(spec=MachineState)
    state.last_applied_event_time = now
    state.last_applied_event_created_at = now
    state.last_applied_event_id = uuid.uuid4()
    incoming = MachineStateEventCreate(
        machine_id=uuid.uuid4(), line_id=uuid.uuid4(), plant_id=uuid.uuid4(),
        new_state="RUNNING", event_time=now + timedelta(seconds=1),
    )
    assert _is_newer(incoming, state, now + timedelta(seconds=1)) is True


def test_is_newer_earlier_event_time_is_stale():
    from app.api.machine_events import _is_newer
    from app.schemas import MachineStateEventCreate
    from app.models.machine_event import MachineState
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    state = MagicMock(spec=MachineState)
    state.last_applied_event_time = now + timedelta(seconds=1)
    state.last_applied_event_created_at = now + timedelta(seconds=1)
    state.last_applied_event_id = uuid.uuid4()
    incoming = MachineStateEventCreate(
        machine_id=uuid.uuid4(), line_id=uuid.uuid4(), plant_id=uuid.uuid4(),
        new_state="RUNNING", event_time=now,
    )
    assert _is_newer(incoming, state, now) is False


def test_is_newer_same_event_time_created_at_tiebreak():
    from app.api.machine_events import _is_newer
    from app.schemas import MachineStateEventCreate
    from app.models.machine_event import MachineState
    from datetime import timedelta
    t = datetime.now(timezone.utc)
    state = MagicMock(spec=MachineState)
    state.last_applied_event_time = t
    state.last_applied_event_created_at = t
    state.last_applied_event_id = uuid.uuid4()
    incoming = MachineStateEventCreate(
        machine_id=uuid.uuid4(), line_id=uuid.uuid4(), plant_id=uuid.uuid4(),
        new_state="RUNNING", event_time=t,
    )
    # Incoming arrived later (now + 1s), so it is newer
    assert _is_newer(incoming, state, t + timedelta(seconds=1)) is True


def test_is_newer_same_event_time_older_created_at_is_stale():
    from app.api.machine_events import _is_newer
    from app.schemas import MachineStateEventCreate
    from app.models.machine_event import MachineState
    from datetime import timedelta
    t = datetime.now(timezone.utc)
    state = MagicMock(spec=MachineState)
    state.last_applied_event_time = t
    state.last_applied_event_created_at = t + timedelta(seconds=2)
    state.last_applied_event_id = uuid.uuid4()
    incoming = MachineStateEventCreate(
        machine_id=uuid.uuid4(), line_id=uuid.uuid4(), plant_id=uuid.uuid4(),
        new_state="RUNNING", event_time=t,
    )
    # Incoming arrived earlier (now + 1s < now + 2s), so it is stale
    assert _is_newer(incoming, state, t + timedelta(seconds=1)) is False
