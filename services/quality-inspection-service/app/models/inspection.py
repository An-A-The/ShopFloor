import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy import TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


class InspectionBatch(Base):
    """Groups one or more inspection records for a single work order / shift."""

    __tablename__ = "inspection_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    work_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    machine_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    plant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="OPEN")
    total_inspected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_conforming: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_nonconforming: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    records: Mapped[list["InspectionRecord"]] = relationship(
        "InspectionRecord", back_populates="batch"
    )


class InspectionRecord(Base):
    """Single inspection result within a batch."""

    __tablename__ = "inspection_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inspection_batches.id"), nullable=False, index=True
    )
    work_order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    machine_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    plant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    inspected_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    conforming_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    nonconforming_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    inspection_time: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    inspector_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    batch: Mapped["InspectionBatch"] = relationship("InspectionBatch", back_populates="records")
    nonconformances: Mapped[list["NonconformanceRecord"]] = relationship(  # type: ignore[name-defined]
        "NonconformanceRecord", back_populates="inspection_record"
    )
