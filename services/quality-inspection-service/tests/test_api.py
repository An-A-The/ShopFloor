"""Integration-style tests for S2 REST API using ASGI client with mocked DB."""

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


# ── Health ────────────────────────────────────────────────────────────────────

async def test_liveness(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "alive"


# ── Inspection Batches ────────────────────────────────────────────────────────

def _mock_batch(batch_id=None):
    from app.models.inspection import InspectionBatch
    now = datetime.now(timezone.utc)
    b = MagicMock(spec=InspectionBatch)
    b.id = batch_id or uuid.uuid4()
    b.work_order_id = uuid.uuid4()
    b.machine_id = uuid.uuid4()
    b.line_id = uuid.uuid4()
    b.plant_id = uuid.uuid4()
    b.status = "OPEN"
    b.total_inspected = 0
    b.total_conforming = 0
    b.total_nonconforming = 0
    b.notes = None
    b.opened_at = now
    b.closed_at = None
    b.created_at = now
    b.updated_at = now
    return b


async def test_create_inspection_batch(client: AsyncClient):
    now = datetime.now(timezone.utc)

    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()

    async def fake_refresh(obj):
        if not obj.id:
            obj.id = uuid.uuid4()
        obj.status = obj.status or "OPEN"
        obj.total_inspected = obj.total_inspected if obj.total_inspected is not None else 0
        obj.total_conforming = obj.total_conforming if obj.total_conforming is not None else 0
        obj.total_nonconforming = obj.total_nonconforming if obj.total_nonconforming is not None else 0
        obj.opened_at = now
        obj.created_at = now
        obj.updated_at = now

    mock_session.refresh = fake_refresh

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            "/inspection-batches",
            json={
                "work_order_id": str(uuid.uuid4()),
                "machine_id": str(uuid.uuid4()),
                "line_id": str(uuid.uuid4()),
                "plant_id": str(uuid.uuid4()),
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["status"] == "OPEN"
        assert data["total_inspected"] == 0
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_get_inspection_batch_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/inspection-batches/{uuid.uuid4()}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_submit_to_closed_batch(client: AsyncClient):
    batch = _mock_batch()
    batch.status = "CLOSED"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=batch)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/inspection-batches/{batch.id}/results",
            json={
                "inspected_quantity": 100,
                "conforming_quantity": 90,
                "nonconforming_quantity": 10,
                "inspection_time": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert resp.status_code == 409
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_submit_quantity_mismatch(client: AsyncClient):
    resp = await client.post(
        f"/inspection-batches/{uuid.uuid4()}/results",
        json={
            "inspected_quantity": 100,
            "conforming_quantity": 85,
            "nonconforming_quantity": 10,
            "inspection_time": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert resp.status_code == 422


# ── Nonconformances ───────────────────────────────────────────────────────────

async def test_get_nc_not_found(client: AsyncClient):
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.get(f"/nonconformances/{uuid.uuid4()}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_nc_invalid_transition(client: AsyncClient):
    from app.models.nonconformance import NonconformanceRecord
    now = datetime.now(timezone.utc)
    nc = MagicMock(spec=NonconformanceRecord)
    nc.id = uuid.uuid4()
    nc.status = "DISPOSITIONED"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=nc)

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_db
    try:
        resp = await client.post(
            f"/nonconformances/{nc.id}/transition",
            json={"target_status": "UNDER_REVIEW", "actor": "someone"},
        )
        assert resp.status_code == 422
        assert "Cannot transition" in resp.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_nc_transition_missing_disposition_outcome(client: AsyncClient):
    resp = await client.post(
        f"/nonconformances/{uuid.uuid4()}/transition",
        json={"target_status": "DISPOSITIONED", "actor": "qa-manager"},
    )
    assert resp.status_code == 422


async def test_nc_raise_invalid_severity(client: AsyncClient):
    resp = await client.post(
        f"/nonconformances/inspection-records/{uuid.uuid4()}",
        json={
            "defect_code": "X",
            "defect_category": "Y",
            "severity": "EXTREME",
            "quantity_affected": 1,
            "detected_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert resp.status_code == 422
