from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class MachineEventPayload(BaseModel):
    machine_id: UUID
    line_id: UUID
    plant_id: UUID


class MachineStateChangedPayload(MachineEventPayload):
    """Emitted when a machine transitions between operational states."""
    previous_state: str
    new_state: str
    event_time: datetime
    operator_id: str | None = None
    notes: str | None = None


class MachineDowntimeStartedPayload(MachineEventPayload):
    """Emitted when a machine enters a downtime state."""
    downtime_reason_code: str
    downtime_category: str
    event_time: datetime
    operator_id: str | None = None


class MachineDowntimeEndedPayload(MachineEventPayload):
    """Emitted when a machine exits downtime and resumes production."""
    downtime_start_event_id: UUID
    event_time: datetime
    operator_id: str | None = None
