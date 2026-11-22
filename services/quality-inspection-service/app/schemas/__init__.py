import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.nonconformance import VALID_DISPOSITION_OUTCOMES, VALID_SEVERITIES


# ── Inspection Batch ──────────────────────────────────────────────────────────

class InspectionBatchCreate(BaseModel):
    work_order_id: uuid.UUID
    machine_id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    notes: str | None = None


class InspectionBatchResponse(BaseModel):
    id: uuid.UUID
    work_order_id: uuid.UUID
    machine_id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    status: str
    total_inspected: int
    total_conforming: int
    total_nonconforming: int
    notes: str | None
    opened_at: datetime
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class InspectionBatchListResponse(BaseModel):
    items: list[InspectionBatchResponse]
    total: int
    page: int
    page_size: int


# ── Inspection Record ─────────────────────────────────────────────────────────

class InspectionResultCreate(BaseModel):
    """Submit an inspection result into an existing batch."""
    inspected_quantity: int = Field(..., gt=0)
    conforming_quantity: int = Field(..., ge=0)
    nonconforming_quantity: int = Field(..., ge=0)
    inspection_time: datetime
    inspector_id: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def quantities_must_sum(self) -> "InspectionResultCreate":
        if self.inspected_quantity != self.conforming_quantity + self.nonconforming_quantity:
            raise ValueError(
                "inspected_quantity must equal conforming_quantity + nonconforming_quantity"
            )
        return self


class InspectionRecordResponse(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    work_order_id: uuid.UUID
    machine_id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    inspected_quantity: int
    conforming_quantity: int
    nonconforming_quantity: int
    inspection_time: datetime
    inspector_id: str | None
    notes: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Nonconformance ────────────────────────────────────────────────────────────

class NonconformanceCreate(BaseModel):
    defect_code: str = Field(..., min_length=1, max_length=100)
    defect_category: str = Field(..., min_length=1, max_length=100)
    severity: Literal["CRITICAL", "MAJOR", "MINOR", "OBSERVATION"]
    quantity_affected: int = Field(..., gt=0)
    detected_at: datetime


class NonconformanceResponse(BaseModel):
    id: uuid.UUID
    inspection_record_id: uuid.UUID
    work_order_id: uuid.UUID
    machine_id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    defect_code: str
    defect_category: str
    severity: str
    quantity_affected: int
    detected_at: datetime
    status: str
    disposition_outcome: str | None
    disposition_notes: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    dispositioned_by: str | None
    dispositioned_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class NCTransitionRequest(BaseModel):
    """Advance an NC through its lifecycle."""
    target_status: Literal["UNDER_REVIEW", "DISPOSITIONED"]
    actor: str = Field(..., min_length=1, max_length=255)
    disposition_outcome: str | None = None
    disposition_notes: str | None = None

    @field_validator("disposition_outcome")
    @classmethod
    def validate_disposition_outcome(cls, v):
        if v is not None and v not in VALID_DISPOSITION_OUTCOMES:
            raise ValueError(f"disposition_outcome must be one of {sorted(VALID_DISPOSITION_OUTCOMES)}")
        return v

    @model_validator(mode="after")
    def disposition_requires_outcome(self) -> "NCTransitionRequest":
        if self.target_status == "DISPOSITIONED" and not self.disposition_outcome:
            raise ValueError("disposition_outcome is required when transitioning to DISPOSITIONED")
        return self


# ── Shared error ──────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None
