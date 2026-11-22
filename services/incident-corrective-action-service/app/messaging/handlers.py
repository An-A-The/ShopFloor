"""Event handlers for S4 incident-corrective-action-service.

Creates incidents idempotently using the composite key: {source_event_id}:{source_service}.
"""

import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.incident import Incident, IncidentAuditHistory, ProcessedEvent

log = logging.getLogger(__name__)

SEVERITY_MAP = {
    "CRITICAL": "CRITICAL",
    "MAJOR": "MAJOR",
    "MINOR": "MINOR",
    "OBSERVATION": "OBSERVATION",
}

DOWNTIME_SEVERITY_DEFAULT = "MINOR"


async def _guard_idempotency(session: AsyncSession, event_id: str, event_type: str) -> bool:
    stmt = (
        pg_insert(ProcessedEvent)
        .values(event_id=event_id, event_type=event_type)
        .on_conflict_do_nothing(index_elements=["event_id"])
    )
    result = await session.execute(stmt)
    return result.rowcount == 0


def _build_idempotency_key(source_event_id: str, source_service: str) -> str:
    return f"{source_event_id}:{source_service}"


async def handle_machine_downtime_started(session: AsyncSession, envelope: dict) -> None:
    event_id = envelope["event_id"]
    event_type = envelope["event_type"]
    source_service = envelope.get("source_service", "production-machine-service")

    if await _guard_idempotency(session, event_id, event_type):
        log.debug("Skipping already-processed event %s", event_id)
        return

    p = envelope["payload"]
    machine_id = UUID(p["machine_id"])
    line_id = UUID(p["line_id"])
    plant_id = UUID(p["plant_id"])
    downtime_reason = p.get("downtime_reason_code") or "UNKNOWN"
    downtime_category = p.get("downtime_category") or "UNKNOWN"
    event_time = p.get("event_time") or envelope.get("occurred_at")

    idempotency_key = _build_idempotency_key(event_id, source_service)

    # INSERT ... ON CONFLICT DO NOTHING for incident idempotency
    stmt = (
        pg_insert(Incident)
        .values(
            idempotency_key=idempotency_key,
            source_event_id=event_id,
            source_service=source_service,
            incident_type="MACHINE_DOWNTIME",
            title=f"Machine downtime: {downtime_reason}",
            description=f"Machine {machine_id} entered downtime. Category: {downtime_category}. Reason: {downtime_reason}.",
            severity=DOWNTIME_SEVERITY_DEFAULT,
            status="OPEN",
            machine_id=machine_id,
            line_id=line_id,
            plant_id=plant_id,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    result = await session.execute(stmt)
    if result.rowcount > 0:
        log.info("Created MACHINE_DOWNTIME incident for machine %s, event %s", machine_id, event_id)
    else:
        log.debug("Incident for event %s already exists", event_id)


async def handle_quality_nonconformance_raised(session: AsyncSession, envelope: dict) -> None:
    event_id = envelope["event_id"]
    event_type = envelope["event_type"]
    source_service = envelope.get("source_service", "quality-inspection-service")

    if await _guard_idempotency(session, event_id, event_type):
        log.debug("Skipping already-processed event %s", event_id)
        return

    p = envelope["payload"]
    machine_id_raw = p.get("machine_id")
    line_id_raw = p.get("line_id")
    plant_id_raw = p.get("plant_id")
    machine_id = UUID(machine_id_raw) if machine_id_raw else None
    line_id = UUID(line_id_raw) if line_id_raw else None
    plant_id = UUID(plant_id_raw) if plant_id_raw else None

    severity_raw = p.get("severity", "MINOR")
    severity = SEVERITY_MAP.get(severity_raw, "MINOR")

    defect_code = p.get("defect_code") or "UNKNOWN"
    nc_id = p.get("nc_id") or event_id

    idempotency_key = _build_idempotency_key(event_id, source_service)

    stmt = (
        pg_insert(Incident)
        .values(
            idempotency_key=idempotency_key,
            source_event_id=event_id,
            source_service=source_service,
            incident_type="QUALITY_NC",
            title=f"Nonconformance: {defect_code}",
            description=f"Nonconformance {nc_id} raised. Defect: {defect_code}. Severity: {severity}.",
            severity=severity,
            status="OPEN",
            machine_id=machine_id,
            line_id=line_id,
            plant_id=plant_id,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    result = await session.execute(stmt)
    if result.rowcount > 0:
        log.info("Created QUALITY_NC incident for NC %s, event %s", nc_id, event_id)
    else:
        log.debug("Incident for event %s already exists", event_id)
