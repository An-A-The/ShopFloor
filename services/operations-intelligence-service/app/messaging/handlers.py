"""Event handlers for S3 operations-intelligence-service.

Each handler is called with a parsed JSON payload dict. Handlers write to the
analytics DB in a single transaction that also inserts into processed_events
(idempotency guard). If the event_id already exists in processed_events, the
handler returns immediately without side-effects.
"""

import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analytics import (
    MachineStatusSnapshot,
    MachineDowntimeRecord,
    ProductionCount,
    ProcessedEvent,
)

log = logging.getLogger(__name__)


async def _guard_idempotency(session: AsyncSession, event_id: str, event_type: str) -> bool:
    """Insert into processed_events. Returns True if already processed."""
    stmt = (
        pg_insert(ProcessedEvent)
        .values(event_id=event_id, event_type=event_type)
        .on_conflict_do_nothing(index_elements=["event_id"])
    )
    result = await session.execute(stmt)
    return result.rowcount == 0


async def handle_machine_state_changed(session: AsyncSession, envelope: dict) -> None:
    event_id = envelope["event_id"]
    event_type = envelope["event_type"]

    if await _guard_idempotency(session, event_id, event_type):
        log.debug("Skipping already-processed event %s", event_id)
        return

    p = envelope["payload"]
    machine_id = UUID(p["machine_id"])
    line_id = UUID(p["line_id"])
    plant_id = UUID(p["plant_id"])
    new_state: str = p["new_state"]
    state_entered_at: datetime | None = None
    if p.get("event_time"):
        state_entered_at = datetime.fromisoformat(p["event_time"])

    # Upsert machine snapshot
    stmt = (
        pg_insert(MachineStatusSnapshot)
        .values(
            machine_id=machine_id,
            line_id=line_id,
            plant_id=plant_id,
            current_state=new_state,
            state_entered_at=state_entered_at,
            updated_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_update(
            index_elements=["machine_id"],
            set_={
                "current_state": new_state,
                "state_entered_at": state_entered_at,
                "updated_at": datetime.now(timezone.utc),
            },
        )
    )
    await session.execute(stmt)
    log.debug("Updated machine snapshot %s → %s", machine_id, new_state)


async def handle_machine_downtime_started(session: AsyncSession, envelope: dict) -> None:
    event_id = envelope["event_id"]
    event_type = envelope["event_type"]

    if await _guard_idempotency(session, event_id, event_type):
        return

    p = envelope["payload"]
    machine_id = UUID(p["machine_id"])
    line_id = UUID(p["line_id"])
    plant_id = UUID(p["plant_id"])
    started_at = datetime.fromisoformat(p["event_time"])

    record = MachineDowntimeRecord(
        machine_id=machine_id,
        line_id=line_id,
        plant_id=plant_id,
        source_event_id=event_id,
        downtime_reason_code=p.get("downtime_reason_code"),
        downtime_category=p.get("downtime_category"),
        started_at=started_at,
    )
    session.add(record)
    log.debug("Recorded downtime start for machine %s at %s", machine_id, started_at)


async def handle_machine_downtime_ended(session: AsyncSession, envelope: dict) -> None:
    event_id = envelope["event_id"]
    event_type = envelope["event_type"]

    if await _guard_idempotency(session, event_id, event_type):
        return

    p = envelope["payload"]
    machine_id = UUID(p["machine_id"])
    ended_at = datetime.fromisoformat(p["event_time"])

    # Close the most recent open downtime record for this machine
    result = await session.execute(
        select(MachineDowntimeRecord)
        .where(
            MachineDowntimeRecord.machine_id == machine_id,
            MachineDowntimeRecord.ended_at.is_(None),
        )
        .order_by(MachineDowntimeRecord.started_at.desc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    record = result.scalar_one_or_none()
    if record:
        record.ended_at = ended_at
        log.debug("Closed downtime for machine %s at %s", machine_id, ended_at)
    else:
        log.warning("No open downtime record found for machine %s when processing ended event", machine_id)


async def handle_quality_inspection_completed(session: AsyncSession, envelope: dict) -> None:
    event_id = envelope["event_id"]
    event_type = envelope["event_type"]

    if await _guard_idempotency(session, event_id, event_type):
        return

    p = envelope["payload"]
    machine_id = UUID(p["machine_id"])
    line_id = UUID(p["line_id"])
    plant_id = UUID(p["plant_id"])
    batch_id: str = p["batch_id"]
    inspection_time = datetime.fromisoformat(p.get("closed_at") or p.get("inspection_time") or envelope["occurred_at"])
    total_inspected: int = p.get("total_inspected", 0)
    total_conforming: int = p.get("total_conforming", 0)
    total_nonconforming: int = p.get("total_nonconforming", 0)

    record = ProductionCount(
        machine_id=machine_id,
        line_id=line_id,
        plant_id=plant_id,
        source_batch_id=batch_id,
        source_event_id=event_id,
        inspection_time=inspection_time,
        total_inspected=total_inspected,
        total_conforming=total_conforming,
        total_nonconforming=total_nonconforming,
    )
    session.add(record)
    log.debug("Recorded production counts for machine %s batch %s", machine_id, batch_id)
