"""Tests for S3 OEE calculation engine and analytics REST API."""

import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.database import get_db
from app.oee import compute_oee


# ── OEE engine unit tests ─────────────────────────────────────────────────────

def test_oee_full_all_components():
    result = compute_oee(
        planned_production_time_seconds=28800.0,  # 8 hours
        total_downtime_seconds=3600.0,            # 1 hour
        total_pieces=1000,
        good_pieces=950,
        ideal_cycle_time_seconds=24.0,
    )
    assert result.data_quality == "FULL"
    assert result.run_time_seconds == 25200.0
    expected_avail = 25200.0 / 28800.0
    assert abs(result.availability - expected_avail) < 1e-9
    # performance = (1000 * 24) / 25200 ≈ 0.952
    expected_perf = (1000 * 24.0) / 25200.0
    assert abs(result.performance - expected_perf) < 1e-9
    assert abs(result.quality - 0.95) < 1e-9
    expected_oee = expected_avail * expected_perf * 0.95
    assert abs(result.oee - expected_oee) < 1e-9


def test_oee_partial_no_ict():
    result = compute_oee(
        planned_production_time_seconds=3600.0,
        total_downtime_seconds=600.0,
        total_pieces=100,
        good_pieces=90,
        ideal_cycle_time_seconds=None,
    )
    assert result.data_quality == "PARTIAL"
    assert result.oee is None
    assert result.performance is None
    assert result.availability is not None
    assert result.quality is not None


def test_oee_partial_no_pieces():
    result = compute_oee(
        planned_production_time_seconds=3600.0,
        total_downtime_seconds=600.0,
        total_pieces=0,
        good_pieces=0,
        ideal_cycle_time_seconds=30.0,
    )
    assert result.data_quality == "PARTIAL"
    assert result.quality is None
    assert result.performance is None


def test_oee_unavailable_zero_ppt():
    result = compute_oee(
        planned_production_time_seconds=0.0,
        total_downtime_seconds=0.0,
        total_pieces=100,
        good_pieces=100,
        ideal_cycle_time_seconds=10.0,
    )
    assert result.data_quality == "UNAVAILABLE"
    assert result.oee is None


def test_oee_unavailable_downtime_exceeds_ppt():
    result = compute_oee(
        planned_production_time_seconds=3600.0,
        total_downtime_seconds=4000.0,  # more than PPT
        total_pieces=10,
        good_pieces=10,
        ideal_cycle_time_seconds=10.0,
    )
    assert result.data_quality == "UNAVAILABLE"
    assert result.run_time_seconds == 0.0


def test_oee_performance_clamped_to_one():
    # Very fast production — performance would exceed 100%
    result = compute_oee(
        planned_production_time_seconds=3600.0,
        total_downtime_seconds=0.0,
        total_pieces=10000,
        good_pieces=10000,
        ideal_cycle_time_seconds=1.0,  # 1s ICT, 10000 pieces in 3600s → 277%
    )
    assert result.performance == 1.0


# ── Analytics API tests ───────────────────────────────────────────────────────

@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def test_liveness(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200


async def test_get_machine_status_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/analytics/machines/{uuid.uuid4()}/status")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_get_machine_status_found(client: AsyncClient):
    from app.models.analytics import MachineStatusSnapshot
    machine_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    snapshot = MagicMock(spec=MachineStatusSnapshot)
    snapshot.machine_id = machine_id
    snapshot.line_id = uuid.uuid4()
    snapshot.plant_id = uuid.uuid4()
    snapshot.current_state = "RUNNING"
    snapshot.state_entered_at = now
    snapshot.updated_at = now

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=snapshot)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/analytics/machines/{machine_id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["current_state"] == "RUNNING"
        assert data["machine_id"] == str(machine_id)
    finally:
        app.dependency_overrides.pop(get_db, None)
