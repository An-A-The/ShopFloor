"""Incident and corrective action models for S4."""

import uuid
from datetime import datetime

from sqlalchemy import Text, TIMESTAMP, ForeignKey, CheckConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base

# ── Lifecycle constants ────────────────────────────────────────────────────────
INCIDENT_VALID_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"INVESTIGATING"},
    "INVESTIGATING": {"RESOLVED"},
    "RESOLVED": {"CLOSED"},
    "CLOSED": set(),
}

INCIDENT_TYPES = {"MACHINE_DOWNTIME", "QUALITY_NC"}
INCIDENT_SEVERITIES = {"CRITICAL", "MAJOR", "MINOR", "OBSERVATION"}
CA_STATUSES = {"OPEN", "COMPLETED", "CANCELLED"}


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Composite idempotency key: "{source_event_id}:{source_service}"
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    source_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_service: Mapped[str] = mapped_column(Text, nullable=False)
    incident_type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(Text, nullable=False, default="MINOR")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    machine_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    line_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    plant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(Text, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    corrective_actions: Mapped[list["CorrectiveAction"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    audit_history: Mapped[list["IncidentAuditHistory"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan", order_by="IncidentAuditHistory.timestamp"
    )

    __table_args__ = (
        CheckConstraint("status IN ('OPEN','INVESTIGATING','RESOLVED','CLOSED')", name="ck_incident_status"),
        CheckConstraint("severity IN ('CRITICAL','MAJOR','MINOR','OBSERVATION')", name="ck_incident_severity"),
        CheckConstraint("incident_type IN ('MACHINE_DOWNTIME','QUALITY_NC')", name="ck_incident_type"),
        Index("ix_incidents_status", "status"),
        Index("ix_incidents_machine_id", "machine_id"),
        Index("ix_incidents_line_id", "line_id"),
    )


class CorrectiveAction(Base):
    __tablename__ = "corrective_actions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action_type: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    assigned_to: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_date: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    completed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    incident: Mapped["Incident"] = relationship(back_populates="corrective_actions")

    __table_args__ = (
        CheckConstraint("status IN ('OPEN','COMPLETED','CANCELLED')", name="ck_ca_status"),
    )


class IncidentAuditHistory(Base):
    __tablename__ = "incident_audit_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    incident: Mapped["Incident"] = relationship(back_populates="audit_history")


class ProcessedEvent(Base):
    """Idempotency guard."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
