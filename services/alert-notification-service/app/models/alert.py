"""SQLAlchemy models for the Alert & Notification Service (S5)."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The RabbitMQ event_type this rule listens to.
    # Examples: machine.state.changed, machine.downtime.started,
    #           quality.nonconformance.raised
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    # Optional payload filter. If condition_key/value are set the rule only fires
    # when envelope["payload"][condition_key] == condition_value.
    # Null means "fire on every matching event_type".
    condition_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    condition_value: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Where to deliver the notification
    webhook_url: Mapped[str] = mapped_column(Text, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )

    notifications: Mapped[list["AlertNotification"]] = relationship(
        back_populates="rule", lazy="raise"
    )


class AlertNotification(Base):
    __tablename__ = "alert_notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True
    )

    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    event_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)

    webhook_url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # DELIVERED | FAILED
    attempts: Mapped[int] = mapped_column(default=1, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    rule: Mapped[AlertRule] = relationship(back_populates="notifications", lazy="raise")
