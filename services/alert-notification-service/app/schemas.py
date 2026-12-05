"""Pydantic schemas for S5 Alert & Notification Service."""
import uuid
from datetime import datetime

from pydantic import BaseModel, HttpUrl, field_validator


# ── Alert Rule schemas ────────────────────────────────────────────────────────

class AlertRuleCreate(BaseModel):
    name: str
    description: str | None = None
    event_type: str
    condition_key: str | None = None
    condition_value: str | None = None
    webhook_url: str
    is_active: bool = True


class AlertRuleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    condition_key: str | None = None
    condition_value: str | None = None
    webhook_url: str | None = None
    is_active: bool | None = None


class AlertRuleResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    event_type: str
    condition_key: str | None
    condition_value: str | None
    webhook_url: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Alert Notification schemas ────────────────────────────────────────────────

class AlertNotificationResponse(BaseModel):
    id: uuid.UUID
    rule_id: uuid.UUID
    event_type: str
    event_payload: dict
    webhook_url: str
    status: str
    attempts: int
    error_message: str | None
    delivered_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
