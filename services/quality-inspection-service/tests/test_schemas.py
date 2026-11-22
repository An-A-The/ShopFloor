"""Unit tests for S2 schemas and NC lifecycle logic."""

import uuid
from datetime import datetime, timezone

import pytest

from app.schemas import (
    InspectionBatchCreate,
    InspectionResultCreate,
    NonconformanceCreate,
    NCTransitionRequest,
)
from app.models.nonconformance import NC_VALID_TRANSITIONS


# ── InspectionBatchCreate ─────────────────────────────────────────────────────

def test_inspection_batch_create_valid():
    obj = InspectionBatchCreate(
        work_order_id=uuid.uuid4(),
        machine_id=uuid.uuid4(),
        line_id=uuid.uuid4(),
        plant_id=uuid.uuid4(),
    )
    assert obj.notes is None


# ── InspectionResultCreate ────────────────────────────────────────────────────

def test_inspection_result_valid():
    obj = InspectionResultCreate(
        inspected_quantity=100,
        conforming_quantity=90,
        nonconforming_quantity=10,
        inspection_time=datetime.now(timezone.utc),
    )
    assert obj.inspected_quantity == 100


def test_inspection_result_quantity_mismatch():
    with pytest.raises(Exception, match="inspected_quantity"):
        InspectionResultCreate(
            inspected_quantity=100,
            conforming_quantity=85,
            nonconforming_quantity=10,
            inspection_time=datetime.now(timezone.utc),
        )


def test_inspection_result_zero_nonconforming():
    obj = InspectionResultCreate(
        inspected_quantity=50,
        conforming_quantity=50,
        nonconforming_quantity=0,
        inspection_time=datetime.now(timezone.utc),
    )
    assert obj.nonconforming_quantity == 0


def test_inspection_result_zero_inspected_rejected():
    with pytest.raises(Exception):
        InspectionResultCreate(
            inspected_quantity=0,
            conforming_quantity=0,
            nonconforming_quantity=0,
            inspection_time=datetime.now(timezone.utc),
        )


# ── NonconformanceCreate ──────────────────────────────────────────────────────

def test_nonconformance_create_valid():
    obj = NonconformanceCreate(
        defect_code="DIM-001",
        defect_category="DIMENSIONAL",
        severity="MAJOR",
        quantity_affected=5,
        detected_at=datetime.now(timezone.utc),
    )
    assert obj.severity == "MAJOR"


def test_nonconformance_invalid_severity():
    with pytest.raises(Exception):
        NonconformanceCreate(
            defect_code="DIM-001",
            defect_category="DIMENSIONAL",
            severity="EXTREME",
            quantity_affected=5,
            detected_at=datetime.now(timezone.utc),
        )


def test_nonconformance_zero_quantity_rejected():
    with pytest.raises(Exception):
        NonconformanceCreate(
            defect_code="DIM-001",
            defect_category="DIMENSIONAL",
            severity="MINOR",
            quantity_affected=0,
            detected_at=datetime.now(timezone.utc),
        )


# ── NCTransitionRequest ───────────────────────────────────────────────────────

def test_nc_transition_to_under_review():
    obj = NCTransitionRequest(target_status="UNDER_REVIEW", actor="qa-lead")
    assert obj.disposition_outcome is None


def test_nc_transition_to_dispositioned_requires_outcome():
    with pytest.raises(Exception, match="disposition_outcome"):
        NCTransitionRequest(target_status="DISPOSITIONED", actor="qa-manager")


def test_nc_transition_dispositioned_with_outcome():
    obj = NCTransitionRequest(
        target_status="DISPOSITIONED",
        actor="qa-manager",
        disposition_outcome="SCRAP",
    )
    assert obj.disposition_outcome == "SCRAP"


def test_nc_transition_invalid_disposition_outcome():
    with pytest.raises(Exception):
        NCTransitionRequest(
            target_status="DISPOSITIONED",
            actor="qa-manager",
            disposition_outcome="DELETE",
        )


# ── NC lifecycle transition table ─────────────────────────────────────────────

def test_nc_valid_transitions_open():
    assert NC_VALID_TRANSITIONS["OPEN"] == {"UNDER_REVIEW"}


def test_nc_valid_transitions_under_review():
    assert NC_VALID_TRANSITIONS["UNDER_REVIEW"] == {"DISPOSITIONED"}


def test_nc_valid_transitions_dispositioned_terminal():
    assert NC_VALID_TRANSITIONS["DISPOSITIONED"] == set()
