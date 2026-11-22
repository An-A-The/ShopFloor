import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy import TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base

# NC lifecycle: OPEN → UNDER_REVIEW → DISPOSITIONED
NC_VALID_TRANSITIONS = {
    "OPEN": {"UNDER_REVIEW"},
    "UNDER_REVIEW": {"DISPOSITIONED"},
    "DISPOSITIONED": set(),
}

VALID_SEVERITIES = {"CRITICAL", "MAJOR", "MINOR", "OBSERVATION"}

VALID_DISPOSITION_OUTCOMES = {
    "USE_AS_IS",
    "REWORK",
    "SCRAP",
    "RETURN_TO_SUPPLIER",
    "CONCESSION",
}


class NonconformanceRecord(Base):
    """A single nonconformance raised during inspection. Follows OPEN → UNDER_REVIEW → DISPOSITIONED."""

    __tablename__ = "nonconformance_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    inspection_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inspection_records.id"), nullable=False, index=True
    )
    work_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    machine_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    plant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    defect_code: Mapped[str] = mapped_column(String(100), nullable=False)
    defect_category: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity_affected: Mapped[int] = mapped_column(Integer, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="OPEN")
    disposition_outcome: Mapped[str | None] = mapped_column(String(100), nullable=True)
    disposition_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    dispositioned_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dispositioned_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    inspection_record: Mapped["InspectionRecord"] = relationship(  # type: ignore[name-defined]
        "InspectionRecord", back_populates="nonconformances"
    )
