import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


# ── Production Line ───────────────────────────────────────────────────────────

class ProductionLineCreate(BaseModel):
    plant_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    status: Literal["ACTIVE", "INACTIVE", "MAINTENANCE"] = "ACTIVE"
    ideal_cycle_time_seconds: int | None = Field(None, gt=0)


class ProductionLineResponse(BaseModel):
    id: uuid.UUID
    plant_id: uuid.UUID
    name: str
    description: str | None
    status: str
    ideal_cycle_time_seconds: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProductionLineListResponse(BaseModel):
    items: list[ProductionLineResponse]
    total: int
    page: int
    page_size: int


# ── Machine ───────────────────────────────────────────────────────────────────

class MachineCreate(BaseModel):
    line_id: uuid.UUID
    plant_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=255)
    machine_type: str = Field(..., min_length=1, max_length=100)
    serial_number: str | None = None
    status: Literal["ACTIVE", "INACTIVE", "DECOMMISSIONED"] = "ACTIVE"
    ideal_cycle_time_seconds: int | None = Field(None, gt=0)


class MachineResponse(BaseModel):
    id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    name: str
    machine_type: str
    serial_number: str | None
    status: str
    ideal_cycle_time_seconds: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MachineListResponse(BaseModel):
    items: list[MachineResponse]
    total: int
    page: int
    page_size: int


# ── Machine State Event ───────────────────────────────────────────────────────

VALID_STATES = {"RUNNING", "IDLE", "STOPPED", "FAULT"}
VALID_EVENT_TYPES = {"STATE_CHANGE"}
DOWNTIME_STATES = {"STOPPED", "FAULT"}


class MachineStateEventCreate(BaseModel):
    """
    Inbound payload from a machine. event_id is caller-provided for idempotency.
    """
    event_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    machine_id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    new_state: Literal["RUNNING", "IDLE", "STOPPED", "FAULT"]
    event_time: datetime
    operator_id: str | None = None
    notes: str | None = None
    downtime_reason_code: str | None = None
    downtime_category: str | None = None

    @field_validator("downtime_reason_code")
    @classmethod
    def downtime_code_requires_downtime_state(cls, v, info):
        if v is not None:
            new_state = info.data.get("new_state")
            if new_state not in DOWNTIME_STATES:
                raise ValueError(
                    "downtime_reason_code is only valid when new_state is STOPPED or FAULT"
                )
        return v


class MachineStateEventResponse(BaseModel):
    event_id: uuid.UUID
    machine_id: uuid.UUID
    current_state: str
    previous_state: str | None
    event_time: datetime
    state_entered_at: datetime | None
    downtime_period_opened: bool
    downtime_period_closed: bool

    model_config = {"from_attributes": False}


# ── Machine State ─────────────────────────────────────────────────────────────

class MachineStateResponse(BaseModel):
    machine_id: uuid.UUID
    current_state: str
    last_applied_event_id: uuid.UUID | None
    last_applied_event_time: datetime | None
    state_entered_at: datetime | None
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Downtime ──────────────────────────────────────────────────────────────────

class DowntimePeriodResponse(BaseModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None
    downtime_reason_code: str | None
    downtime_category: str | None
    severity: str | None

    model_config = {"from_attributes": True}


# ── Shared error ──────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None
