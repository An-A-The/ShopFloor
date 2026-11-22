"""Unit tests for S1 schemas and machine state event logic."""

import uuid
from datetime import datetime, timezone

import pytest

from app.schemas import (
    MachineStateEventCreate,
    ProductionLineCreate,
    MachineCreate,
)


# ── ProductionLineCreate ──────────────────────────────────────────────────────

def test_production_line_create_valid():
    obj = ProductionLineCreate(
        plant_id=uuid.uuid4(),
        name="Line A",
        ideal_cycle_time_seconds=30,
    )
    assert obj.status == "ACTIVE"
    assert obj.ideal_cycle_time_seconds == 30


def test_production_line_create_invalid_status():
    with pytest.raises(Exception):
        ProductionLineCreate(plant_id=uuid.uuid4(), name="X", status="UNKNOWN")


def test_production_line_create_invalid_cycle_time():
    with pytest.raises(Exception):
        ProductionLineCreate(plant_id=uuid.uuid4(), name="X", ideal_cycle_time_seconds=0)


# ── MachineCreate ─────────────────────────────────────────────────────────────

def test_machine_create_valid():
    obj = MachineCreate(
        line_id=uuid.uuid4(),
        plant_id=uuid.uuid4(),
        name="CNC-01",
        machine_type="CNC",
    )
    assert obj.status == "ACTIVE"


# ── MachineStateEventCreate ───────────────────────────────────────────────────

def test_machine_state_event_valid_running():
    evt = MachineStateEventCreate(
        machine_id=uuid.uuid4(),
        line_id=uuid.uuid4(),
        plant_id=uuid.uuid4(),
        new_state="RUNNING",
        event_time=datetime.now(timezone.utc),
    )
    assert evt.new_state == "RUNNING"


def test_machine_state_event_valid_fault_with_reason():
    evt = MachineStateEventCreate(
        machine_id=uuid.uuid4(),
        line_id=uuid.uuid4(),
        plant_id=uuid.uuid4(),
        new_state="FAULT",
        event_time=datetime.now(timezone.utc),
        downtime_reason_code="MECH-001",
        downtime_category="MECHANICAL",
    )
    assert evt.downtime_reason_code == "MECH-001"


def test_machine_state_event_downtime_code_invalid_for_running():
    """downtime_reason_code is only valid when new_state is STOPPED or FAULT."""
    with pytest.raises(Exception):
        MachineStateEventCreate(
            machine_id=uuid.uuid4(),
            line_id=uuid.uuid4(),
            plant_id=uuid.uuid4(),
            new_state="RUNNING",
            event_time=datetime.now(timezone.utc),
            downtime_reason_code="MECH-001",
        )


def test_machine_state_event_invalid_state():
    with pytest.raises(Exception):
        MachineStateEventCreate(
            machine_id=uuid.uuid4(),
            line_id=uuid.uuid4(),
            plant_id=uuid.uuid4(),
            new_state="BROKEN",
            event_time=datetime.now(timezone.utc),
        )


def test_machine_state_event_default_event_id():
    evt = MachineStateEventCreate(
        machine_id=uuid.uuid4(),
        line_id=uuid.uuid4(),
        plant_id=uuid.uuid4(),
        new_state="IDLE",
        event_time=datetime.now(timezone.utc),
    )
    assert evt.event_id is not None


def test_machine_state_event_explicit_event_id():
    eid = uuid.uuid4()
    evt = MachineStateEventCreate(
        event_id=eid,
        machine_id=uuid.uuid4(),
        line_id=uuid.uuid4(),
        plant_id=uuid.uuid4(),
        new_state="IDLE",
        event_time=datetime.now(timezone.utc),
    )
    assert evt.event_id == eid
