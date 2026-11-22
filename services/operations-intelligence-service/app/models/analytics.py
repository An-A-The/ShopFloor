"""Analytics models for S3 operations-intelligence-service."""

import uuid
from datetime import datetime

from sqlalchemy import Text, Numeric, BigInteger, TIMESTAMP, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class MachineStatusSnapshot(Base):
    """Tracks the latest known state for each machine (upserted on state change events)."""

    __tablename__ = "machine_status_snapshots"

    machine_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    plant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    current_state: Mapped[str] = mapped_column(Text, nullable=False)
    state_entered_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MachineDowntimeRecord(Base):
    """Mirrors downtime periods received from machine events."""

    __tablename__ = "machine_downtime_records"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    machine_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    plant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # source_event_id is the event_id from the downtime.started event envelope
    source_event_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    downtime_reason_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    downtime_category: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_machine_downtime_machine_started", "machine_id", "started_at"),
        Index("ix_machine_downtime_line_started", "line_id", "started_at"),
    )


class ProductionCount(Base):
    """Accumulates inspection result data received from quality events."""

    __tablename__ = "production_counts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    machine_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    plant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # source_batch_id is the inspection batch UUID from quality service
    source_batch_id: Mapped[str] = mapped_column(Text, nullable=False)
    # source_event_id deduplicates re-delivered events
    source_event_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    inspection_time: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    total_inspected: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_conforming: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_nonconforming: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_production_counts_machine_time", "machine_id", "inspection_time"),
        Index("ix_production_counts_line_time", "line_id", "inspection_time"),
    )


class ProcessedEvent(Base):
    """Idempotency guard: tracks event_ids that have already been processed."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
