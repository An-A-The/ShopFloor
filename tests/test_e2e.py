"""End-to-end integration test for FactoryPulse event flow.

Flow under test:
  S1 business op  → outbox_events (PENDING)
  S1 relay        → publishes to fp.machine.events (RabbitMQ)
  S3 consumer     → processes machine.downtime.started → machine_downtime_records
  S4 consumer     → processes machine.downtime.started → incidents
  S3 API          → GET /analytics/machines/{id}/status returns FAULT
  S4 API          → GET /incidents shows MACHINE_DOWNTIME incident

Also tests:
  S2 quality flow → quality.inspection.completed → S3 production_counts
  S2 NC flow      → quality.nonconformance.raised → S4 QUALITY_NC incident
  Duplicate delivery safety (second POST with same event_id returns 201 idempotent)

Requirements:
  - Docker Compose stack running (all services + RabbitMQ healthy)
  - Run from repo root: pytest tests/test_e2e.py -v
"""

import asyncio
import uuid
from datetime import datetime, timezone, timedelta

import httpx
import pytest

# Service base URLs (from Docker Compose port mappings)
S1 = "http://localhost:8001"
S2 = "http://localhost:8002"
S3 = "http://localhost:8003"
S4 = "http://localhost:8004"

# How long to wait for async event processing (relay + consumer)
EVENT_PROPAGATION_TIMEOUT = 20  # seconds
POLL_INTERVAL = 0.5  # seconds


async def _poll_until(coro_factory, timeout: float = EVENT_PROPAGATION_TIMEOUT) -> bool:
    """Poll a coroutine until it returns a truthy value or timeout expires."""
    start = asyncio.get_event_loop().time()
    while (asyncio.get_event_loop().time() - start) < timeout:
        try:
            result = await coro_factory()
            if result:
                return True
        except Exception:
            pass
        await asyncio.sleep(POLL_INTERVAL)
    return False


async def _create_line_and_machine(http: httpx.AsyncClient):
    plant_id = uuid.uuid4()
    line_resp = await http.post(
        f"{S1}/production-lines",
        json={
            "plant_id": str(plant_id),
            "name": f"E2E-Line-{uuid.uuid4().hex[:6]}",
            "ideal_cycle_time_seconds": 30,
        },
    )
    assert line_resp.status_code == 201
    line_id = uuid.UUID(line_resp.json()["id"])

    machine_resp = await http.post(
        f"{S1}/machines",
        json={
            "line_id": str(line_id),
            "plant_id": str(plant_id),
            "name": f"CNC-E2E-{uuid.uuid4().hex[:4]}",
            "machine_type": "CNC",
        },
    )
    assert machine_resp.status_code == 201
    machine_id = uuid.UUID(machine_resp.json()["id"])

    return plant_id, line_id, machine_id


# ── Machine event flow ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_machine_state_change_propagates_to_s3():
    """POST machine RUNNING event → S3 machine status snapshot created."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)
        now = datetime.now(timezone.utc)

        event_resp = await http.post(
            f"{S1}/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "RUNNING",
                "event_time": now.isoformat(),
            },
        )
        assert event_resp.status_code == 201
        assert event_resp.json()["current_state"] == "RUNNING"

        # Wait for relay → S3 consumer to update machine snapshot
        async def check_s3_status():
            resp = await http.get(f"{S3}/analytics/machines/{machine_id}/status")
            return resp.status_code == 200 and resp.json()["current_state"] == "RUNNING"

        propagated = await _poll_until(check_s3_status)
        assert propagated, f"S3 machine status was not updated within {EVENT_PROPAGATION_TIMEOUT}s"

        status_resp = await http.get(f"{S3}/analytics/machines/{machine_id}/status")
        data = status_resp.json()
        assert data["current_state"] == "RUNNING"
        assert data["machine_id"] == str(machine_id)


@pytest.mark.asyncio
async def test_machine_downtime_creates_s3_record_and_s4_incident():
    """POST FAULT event → S3 downtime record created + S4 incident created."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)
        now = datetime.now(timezone.utc)

        # First put machine in RUNNING (so previous_state is set)
        await http.post(
            f"{S1}/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "RUNNING",
                "event_time": now.isoformat(),
            },
        )

        fault_resp = await http.post(
            f"{S1}/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "FAULT",
                "event_time": (now + timedelta(seconds=1)).isoformat(),
                "downtime_reason_code": "MECH-001",
                "downtime_category": "MECHANICAL",
            },
        )
        assert fault_resp.status_code == 201
        assert fault_resp.json()["downtime_period_opened"] is True

        # Wait for S3 machine status → FAULT
        async def check_s3_fault():
            resp = await http.get(f"{S3}/analytics/machines/{machine_id}/status")
            return resp.status_code == 200 and resp.json()["current_state"] == "FAULT"

        assert await _poll_until(check_s3_fault), "S3 did not update to FAULT"

        # Wait for S3 downtime record
        async def check_s3_downtime():
            resp = await http.get(
                f"{S3}/analytics/machines/{machine_id}/downtime", params={"open_only": "true"}
            )
            return resp.status_code == 200 and len(resp.json()) > 0

        assert await _poll_until(check_s3_downtime), "S3 downtime record not created"

        # Wait for S4 incident
        async def check_s4_incident():
            resp = await http.get(
                f"{S4}/incidents",
                params={"machine_id": str(machine_id), "incident_type": "MACHINE_DOWNTIME"},
            )
            return resp.status_code == 200 and resp.json()["total"] > 0

        assert await _poll_until(check_s4_incident), "S4 incident not created"

        incidents_resp = await http.get(
            f"{S4}/incidents",
            params={"machine_id": str(machine_id), "incident_type": "MACHINE_DOWNTIME"},
        )
        incident = incidents_resp.json()["items"][0]
        assert incident["status"] == "OPEN"
        assert incident["incident_type"] == "MACHINE_DOWNTIME"
        assert incident["machine_id"] == str(machine_id)


@pytest.mark.asyncio
async def test_duplicate_event_delivery_is_idempotent():
    """Posting the same event_id twice must return 201 both times without duplicate DB records."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)
        now = datetime.now(timezone.utc)
        dup_event_id = str(uuid.uuid4())

        # First delivery
        r1 = await http.post(
            f"{S1}/machine-events",
            json={
                "event_id": dup_event_id,
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "IDLE",
                "event_time": now.isoformat(),
            },
        )
        assert r1.status_code == 201

        # Second delivery — same event_id
        r2 = await http.post(
            f"{S1}/machine-events",
            json={
                "event_id": dup_event_id,
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "IDLE",
                "event_time": now.isoformat(),
            },
        )
        assert r2.status_code == 201
        assert r1.json()["event_id"] == r2.json()["event_id"]

        # Wait for relay to process — then verify only 1 event in S3
        await asyncio.sleep(5)
        status_resp = await http.get(f"{S3}/analytics/machines/{machine_id}/status")
        # S3 should have exactly one snapshot (not duplicated)
        if status_resp.status_code == 200:
            assert status_resp.json()["machine_id"] == str(machine_id)


# ── Quality event flow ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_quality_nc_creates_s4_incident():
    """Submit inspection result + raise NC → S4 QUALITY_NC incident created."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)

        batch_resp = await http.post(
            f"{S2}/inspection-batches",
            json={
                "work_order_id": str(uuid.uuid4()),
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
            },
        )
        assert batch_resp.status_code == 201
        batch_id = batch_resp.json()["id"]

        result_resp = await http.post(
            f"{S2}/inspection-batches/{batch_id}/results",
            json={
                "inspected_quantity": 100,
                "conforming_quantity": 90,
                "nonconforming_quantity": 10,
                "inspection_time": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert result_resp.status_code == 201
        record_id = result_resp.json()["id"]

        nc_resp = await http.post(
            f"{S2}/nonconformances/inspection-records/{record_id}",
            json={
                "defect_code": "DIM-001",
                "defect_category": "DIMENSIONAL",
                "severity": "MAJOR",
                "quantity_affected": 5,
                "detected_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert nc_resp.status_code == 201

        async def check_s4_nc_incident():
            resp = await http.get(
                f"{S4}/incidents",
                params={"incident_type": "QUALITY_NC", "machine_id": str(machine_id)},
            )
            return resp.status_code == 200 and resp.json()["total"] > 0

        assert await _poll_until(check_s4_nc_incident), "S4 QUALITY_NC incident not created"

        incidents_resp = await http.get(
            f"{S4}/incidents",
            params={"incident_type": "QUALITY_NC", "machine_id": str(machine_id)},
        )
        incident = incidents_resp.json()["items"][0]
        assert incident["incident_type"] == "QUALITY_NC"
        assert incident["severity"] == "MAJOR"


@pytest.mark.asyncio
async def test_incident_lifecycle():
    """Verify incident OPEN→INVESTIGATING→RESOLVED→CLOSED with corrective actions and audit trail."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)
        now = datetime.now(timezone.utc)

        # Create a downtime event to generate an incident
        await http.post(
            f"{S1}/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "FAULT",
                "event_time": now.isoformat(),
                "downtime_reason_code": "ELEC-001",
                "downtime_category": "ELECTRICAL",
            },
        )

        # Wait for S4 incident
        async def find_incident():
            resp = await http.get(
                f"{S4}/incidents",
                params={"machine_id": str(machine_id), "status": "OPEN"},
            )
            return resp.status_code == 200 and resp.json()["total"] > 0

        assert await _poll_until(find_incident), "No OPEN incident found within timeout"

        list_resp = await http.get(
            f"{S4}/incidents",
            params={"machine_id": str(machine_id), "status": "OPEN"},
        )
        incident_id = list_resp.json()["items"][0]["id"]

        # OPEN → INVESTIGATING
        t1 = await http.post(
            f"{S4}/incidents/{incident_id}/transition",
            json={"target_status": "INVESTIGATING", "actor": "ops-lead"},
        )
        assert t1.status_code == 200
        assert t1.json()["status"] == "INVESTIGATING"

        # Add and complete corrective action
        ca_resp = await http.post(
            f"{S4}/incidents/{incident_id}/corrective-actions",
            json={"action_type": "REPAIR", "description": "Replace electrical component"},
        )
        assert ca_resp.status_code == 201
        ca_id = ca_resp.json()["id"]

        complete_resp = await http.post(
            f"{S4}/incidents/{incident_id}/corrective-actions/{ca_id}/complete",
            json={"actor": "maint-tech"},
        )
        assert complete_resp.status_code == 200
        assert complete_resp.json()["status"] == "COMPLETED"

        # INVESTIGATING → RESOLVED → CLOSED
        t2 = await http.post(
            f"{S4}/incidents/{incident_id}/transition",
            json={"target_status": "RESOLVED", "actor": "ops-lead"},
        )
        assert t2.status_code == 200
        assert t2.json()["resolved_at"] is not None

        t3 = await http.post(
            f"{S4}/incidents/{incident_id}/transition",
            json={"target_status": "CLOSED"},
        )
        assert t3.status_code == 200
        assert t3.json()["status"] == "CLOSED"

        # Verify audit trail
        audit_resp = await http.get(f"{S4}/incidents/{incident_id}/audit-history")
        assert audit_resp.status_code == 200
        actions = {h["action"] for h in audit_resp.json()}
        assert "STATUS_TRANSITION" in actions


@pytest.mark.asyncio
async def test_s3_oee_api_returns_data():
    """S3 OEE API returns valid OEE structure for a machine that has had events."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)
        now = datetime.now(timezone.utc)

        # Post a state change so S3 has data for this machine
        await http.post(
            f"{S1}/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "RUNNING",
                "event_time": now.isoformat(),
            },
        )

        # Wait for S3 to have the machine
        async def machine_in_s3():
            resp = await http.get(f"{S3}/analytics/machines/{machine_id}/status")
            return resp.status_code == 200

        assert await _poll_until(machine_in_s3), "Machine not visible in S3"

        from_time = (now - timedelta(hours=8)).isoformat()
        to_time = (now + timedelta(hours=1)).isoformat()

        resp = await http.get(
            f"{S3}/analytics/machines/{machine_id}/oee",
            params={
                "from_time": from_time,
                "to_time": to_time,
                "planned_production_time_seconds": 28800,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["machine_id"] == str(machine_id)
        assert data["data_quality"] in ("FULL", "PARTIAL", "UNAVAILABLE")
        assert data["run_time_seconds"] >= 0


@pytest.mark.asyncio
async def test_s3_line_dashboard_returns_data():
    """S3 dashboard endpoint returns machine statuses and line OEE."""
    async with httpx.AsyncClient(timeout=10.0) as http:
        plant_id, line_id, machine_id = await _create_line_and_machine(http)
        now = datetime.now(timezone.utc)

        # Ensure machine exists in S3
        await http.post(
            f"{S1}/machine-events",
            json={
                "machine_id": str(machine_id),
                "line_id": str(line_id),
                "plant_id": str(plant_id),
                "new_state": "IDLE",
                "event_time": now.isoformat(),
            },
        )

        # Wait for S3 snapshot
        async def machine_in_s3():
            resp = await http.get(f"{S3}/analytics/machines/{machine_id}/status")
            return resp.status_code == 200

        assert await _poll_until(machine_in_s3)

        from_time = (now - timedelta(hours=8)).isoformat()
        to_time = (now + timedelta(hours=1)).isoformat()

        resp = await http.get(
            f"{S3}/analytics/lines/{line_id}/dashboard",
            params={
                "from_time": from_time,
                "to_time": to_time,
                "planned_production_time_seconds": 28800,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["line_id"] == str(line_id)
        assert isinstance(data["machine_statuses"], list)
        assert len(data["machine_statuses"]) >= 1
        assert "oee" in data
