from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class EventEnvelope(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    event_type: str
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_service: str
    schema_version: str = "1.0"
    payload: dict[str, Any]

    model_config = {"frozen": True}


def build_envelope(
    event_type: str,
    source_service: str,
    payload: BaseModel,
    *,
    event_id: UUID | None = None,
) -> EventEnvelope:
    return EventEnvelope(
        event_id=event_id or uuid4(),
        event_type=event_type,
        source_service=source_service,
        payload=payload.model_dump(mode="json"),
    )
