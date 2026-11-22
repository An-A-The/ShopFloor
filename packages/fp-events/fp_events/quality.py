from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class QualityInspectionPayload(BaseModel):
    """Emitted after an inspection record is finalised."""
    inspection_id: UUID
    work_order_id: UUID
    machine_id: UUID
    line_id: UUID
    plant_id: UUID
    inspected_quantity: int
    conforming_quantity: int
    nonconforming_quantity: int
    inspection_time: datetime


class NonconformanceRaisedPayload(BaseModel):
    """Emitted when a nonconformance record is opened against an inspection."""
    nc_id: UUID
    inspection_id: UUID
    work_order_id: UUID
    machine_id: UUID
    line_id: UUID
    plant_id: UUID
    defect_code: str
    defect_category: str
    severity: str
    quantity_affected: int
    detected_at: datetime
