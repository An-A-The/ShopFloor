import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.broadcast_hub import MachineStateUpdate, hub
from app.database import get_db
from app.models.machine_event import DowntimePeriod, MachineEvent, MachineState, MachineSeverityConfig
from app.models.outbox import OutboxEvent
from app.models.production import Machine
from app.pubsub import publish_machine_event, subscribe_machine_events
from app.schemas import (
    DowntimePeriodResponse,
    MachineStateEventCreate,
    MachineStateEventResponse,
    MachineStateResponse,
)
from fp_auth.jwt import require_scope
from fp_auth.rate_limit import rate_limit

router = APIRouter(prefix="/machine-events", tags=["Machine Events"])

_read = Depends(require_scope("production:read"))
_write = Depends(require_scope("production:write"))
_rl_write = rate_limit(limit=30, window_seconds=60, category="production_write")

DOWNTIME_STATES = {"STOPPED", "FAULT"}
RUNNING_STATES = {"RUNNING", "IDLE"}

EXCHANGE = "sf.machine.events"
ROUTING_KEY_STATE_CHANGED = "machine.state.changed"
ROUTING_KEY_DOWNTIME_STARTED = "machine.downtime.started"
ROUTING_KEY_DOWNTIME_ENDED = "machine.downtime.ended"


def _is_newer(
    incoming: MachineStateEventCreate,
    state: MachineState,
    incoming_created_at: datetime,
) -> bool:
    """Deterministic ordering: (event_time, created_at, event_id) tuple.

    For the incoming event, created_at is approximated as the timestamp
    captured immediately before the DB INSERT (application-side clock).
    """
    if state.last_applied_event_time is None:
        return True
    t_inc = incoming.event_time
    t_cur = state.last_applied_event_time
    if t_inc != t_cur:
        return t_inc > t_cur
    # Same event_time — compare DB insertion timestamps
    c_inc = incoming_created_at
    c_cur = state.last_applied_event_created_at
    if c_cur is not None and c_inc != c_cur:
        return c_inc > c_cur
    # Final tiebreaker: lexicographic event_id
    return str(incoming.event_id) > str(state.last_applied_event_id or "")


@router.post(
    "",
    response_model=MachineStateEventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a machine state-change event",
)
async def ingest_machine_event(
    body: MachineStateEventCreate,
    _: object = _write,
    _rl: object = _rl_write,  # noqa: ARG001
    db: AsyncSession = Depends(get_db),
) -> MachineStateEventResponse:
    # ── 1. Verify machine exists ──────────────────────────────────────────────
    machine: Machine | None = await db.get(Machine, body.machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found")

    # ── 2. Load current machine state under lock ──────────────────────────────
    # Acquired before the INSERT so that concurrent events for the same machine
    # are serialised. The SELECT FOR UPDATE on machine_states also protects the
    # downtime close path.
    state_row = (
        await db.execute(
            select(MachineState)
            .where(MachineState.machine_id == body.machine_id)
            .with_for_update()
        )
    ).scalar_one_or_none()

    previous_state = state_row.current_state if state_row else None

    # ── 3. Persist raw event unconditionally (idempotency at DB level) ────────
    # INSERT ... ON CONFLICT (id) DO NOTHING ensures concurrent duplicate
    # submissions don't raise an IntegrityError; they simply insert 0 rows.
    # Capture now() here so it can serve as the incoming event's created_at
    # approximation for the ordering tiebreaker.
    now = datetime.now(timezone.utc)
    stmt = (
        pg_insert(MachineEvent)
        .values(
            id=body.event_id,
            machine_id=body.machine_id,
            line_id=body.line_id,
            plant_id=body.plant_id,
            event_type="STATE_CHANGE",
            new_state=body.new_state,
            previous_state=previous_state,
            event_time=body.event_time,
            operator_id=body.operator_id,
            notes=body.notes,
            downtime_reason_code=body.downtime_reason_code,
            downtime_category=body.downtime_category,
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    result = await db.execute(stmt)

    if result.rowcount == 0:
        # Duplicate event_id — return current state without any further changes
        await db.commit()
        return MachineStateEventResponse(
            event_id=body.event_id,
            machine_id=body.machine_id,
            current_state=state_row.current_state if state_row else "IDLE",
            previous_state=previous_state,
            event_time=body.event_time,
            state_entered_at=state_row.state_entered_at if state_row else None,
            downtime_period_opened=False,
            downtime_period_closed=False,
        )

    # ── 4. Ordering check ─────────────────────────────────────────────────────
    # Stale events are still persisted above (REQ3); only state/downtime/outbox
    # updates are skipped when the event is out-of-order.
    if state_row and not _is_newer(body, state_row, now):
        await db.commit()
        return MachineStateEventResponse(
            event_id=body.event_id,
            machine_id=body.machine_id,
            current_state=state_row.current_state,
            previous_state=previous_state,
            event_time=body.event_time,
            state_entered_at=state_row.state_entered_at,
            downtime_period_opened=False,
            downtime_period_closed=False,
        )

    # ── 5. Determine severity for downtime ────────────────────────────────────
    severity: str | None = None
    if body.downtime_reason_code:
        cfg = (
            await db.execute(
                select(MachineSeverityConfig).where(
                    MachineSeverityConfig.reason_code == body.downtime_reason_code
                )
            )
        ).scalar_one_or_none()
        if cfg:
            severity = cfg.severity

    # ── 6. Upsert MachineState ────────────────────────────────────────────────
    if state_row:
        state_row.current_state = body.new_state
        state_row.last_applied_event_id = body.event_id
        state_row.last_applied_event_time = body.event_time
        state_row.last_applied_event_created_at = now
        state_row.state_entered_at = body.event_time
        state_row.updated_at = now
    else:
        state_row = MachineState(
            machine_id=body.machine_id,
            current_state=body.new_state,
            last_applied_event_id=body.event_id,
            last_applied_event_time=body.event_time,
            last_applied_event_created_at=now,
            state_entered_at=body.event_time,
        )
        db.add(state_row)

    # ── 7. Downtime management ────────────────────────────────────────────────
    downtime_opened = False
    downtime_closed = False

    if body.new_state in DOWNTIME_STATES:
        # If a downtime period is already open (e.g. STOPPED → FAULT transition),
        # close it before opening a new one so each period represents one continuous
        # failure window.
        existing_open = (
            await db.execute(
                select(DowntimePeriod)
                .where(
                    DowntimePeriod.machine_id == body.machine_id,
                    DowntimePeriod.ended_at.is_(None),
                )
                .order_by(DowntimePeriod.started_at.desc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()
        if existing_open:
            existing_open.end_event_id = body.event_id
            existing_open.ended_at = body.event_time

        dt_period = DowntimePeriod(
            machine_id=body.machine_id,
            line_id=body.line_id,
            plant_id=body.plant_id,
            start_event_id=body.event_id,
            started_at=body.event_time,
            downtime_reason_code=body.downtime_reason_code,
            downtime_category=body.downtime_category,
            severity=severity,
        )
        db.add(dt_period)
        downtime_opened = True

    elif body.new_state in RUNNING_STATES and previous_state in DOWNTIME_STATES:
        open_period = (
            await db.execute(
                select(DowntimePeriod)
                .where(
                    DowntimePeriod.machine_id == body.machine_id,
                    DowntimePeriod.ended_at.is_(None),
                )
                .order_by(DowntimePeriod.started_at.desc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()

        if open_period:
            open_period.end_event_id = body.event_id
            open_period.ended_at = body.event_time
            downtime_closed = True

    # ── 8. Outbox ─────────────────────────────────────────────────────────────
    envelope_id = uuid.uuid4()
    db.add(
        OutboxEvent(
            event_id=envelope_id,
            aggregate_type="Machine",
            aggregate_id=body.machine_id,
            event_type="machine.state.changed",
            exchange=EXCHANGE,
            routing_key=ROUTING_KEY_STATE_CHANGED,
            payload={
                "event_id": str(envelope_id),
                "event_type": "machine.state.changed",
                "occurred_at": now.isoformat(),
                "source_service": "production-machine-service",
                "schema_version": "1.0",
                "payload": {
                    "machine_id": str(body.machine_id),
                    "line_id": str(body.line_id),
                    "plant_id": str(body.plant_id),
                    "previous_state": previous_state,
                    "new_state": body.new_state,
                    "event_time": body.event_time.isoformat(),
                    "operator_id": body.operator_id,
                    "notes": body.notes,
                },
            },
        )
    )

    if downtime_opened:
        dt_start_id = uuid.uuid4()
        db.add(
            OutboxEvent(
                event_id=dt_start_id,
                aggregate_type="Machine",
                aggregate_id=body.machine_id,
                event_type="machine.downtime.started",
                exchange=EXCHANGE,
                routing_key=ROUTING_KEY_DOWNTIME_STARTED,
                payload={
                    "event_id": str(dt_start_id),
                    "event_type": "machine.downtime.started",
                    "occurred_at": now.isoformat(),
                    "source_service": "production-machine-service",
                    "schema_version": "1.0",
                    "payload": {
                        "machine_id": str(body.machine_id),
                        "line_id": str(body.line_id),
                        "plant_id": str(body.plant_id),
                        "downtime_reason_code": body.downtime_reason_code,
                        "downtime_category": body.downtime_category,
                        "event_time": body.event_time.isoformat(),
                        "operator_id": body.operator_id,
                    },
                },
            )
        )

    if downtime_closed:
        dt_end_id = uuid.uuid4()
        db.add(
            OutboxEvent(
                event_id=dt_end_id,
                aggregate_type="Machine",
                aggregate_id=body.machine_id,
                event_type="machine.downtime.ended",
                exchange=EXCHANGE,
                routing_key=ROUTING_KEY_DOWNTIME_ENDED,
                payload={
                    "event_id": str(dt_end_id),
                    "event_type": "machine.downtime.ended",
                    "occurred_at": now.isoformat(),
                    "source_service": "production-machine-service",
                    "schema_version": "1.0",
                    "payload": {
                        "machine_id": str(body.machine_id),
                        "line_id": str(body.line_id),
                        "plant_id": str(body.plant_id),
                        "event_time": body.event_time.isoformat(),
                        "operator_id": body.operator_id,
                    },
                },
            )
        )

    await db.commit()

    update = MachineStateUpdate(
        machine_id=str(body.machine_id),
        line_id=str(body.line_id),
        plant_id=str(body.plant_id),
        new_state=body.new_state,
        previous_state=previous_state or "",
        occurred_at=now.isoformat(),
    )
    # Publish to in-process hub (serves gRPC StreamMachineStatus within this replica).
    hub.publish(update)
    # Publish to Redis Pub/Sub (distributes across all replicas for SSE clients).
    await publish_machine_event(update)

    return MachineStateEventResponse(
        event_id=body.event_id,
        machine_id=body.machine_id,
        current_state=body.new_state,
        previous_state=previous_state,
        event_time=body.event_time,
        state_entered_at=body.event_time,
        downtime_period_opened=downtime_opened,
        downtime_period_closed=downtime_closed,
    )


@router.get(
    "/machines/{machine_id}/state",
    response_model=MachineStateResponse,
    summary="Get current state of a machine",
)
async def get_machine_state(
    machine_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> MachineStateResponse:
    row = (
        await db.execute(
            select(MachineState).where(MachineState.machine_id == machine_id)
        )
    ).scalar_one_or_none()
    if not row:
        machine = await db.get(Machine, machine_id)
        if not machine:
            raise HTTPException(status_code=404, detail="Machine not found")
        raise HTTPException(status_code=404, detail="No state recorded yet for this machine")
    return MachineStateResponse.model_validate(row)


@router.get(
    "/machines/{machine_id}/downtime",
    response_model=list[DowntimePeriodResponse],
    summary="List downtime periods for a machine",
)
async def list_downtime_periods(
    machine_id: uuid.UUID,
    open_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[DowntimePeriodResponse]:
    q = select(DowntimePeriod).where(DowntimePeriod.machine_id == machine_id)
    if open_only:
        q = q.where(DowntimePeriod.ended_at.is_(None))
    q = q.order_by(DowntimePeriod.started_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(q)).scalars().all()
    return [DowntimePeriodResponse.model_validate(r) for r in rows]


@router.get(
    "/stream",
    summary="Server-Sent Events stream of live machine state changes",
    description=(
        "Connect to this endpoint from a browser using EventSource. "
        "Events are JSON objects with machine_id, new_state, previous_state, occurred_at. "
        "Events are distributed across service replicas via Redis Pub/Sub. "
        "A heartbeat is sent every 25 s to keep the connection alive through proxies. "
        "Requires Redis to be available; stream ends cleanly if Redis is unavailable."
    ),
)
async def stream_machine_events(request: Request, _: object = _read):
    async def event_generator():
        yield 'data: {"type":"connected"}\n\n'
        last_heartbeat = time.monotonic()
        async for event in subscribe_machine_events():
            if await request.is_disconnected():
                break
            if event is not None:
                yield f"data: {json.dumps(event)}\n\n"
                last_heartbeat = time.monotonic()
            elif time.monotonic() - last_heartbeat >= 25:
                yield 'data: {"type":"heartbeat"}\n\n'
                last_heartbeat = time.monotonic()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/machines/{machine_id}/history",
    summary="Paginated event history for a machine",
)
async def list_machine_event_history(
    machine_id: uuid.UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    machine = await db.get(Machine, machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found")

    q = (
        select(MachineEvent)
        .where(MachineEvent.machine_id == machine_id)
        .order_by(MachineEvent.event_time.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "event_id": str(r.id),
            "machine_id": str(r.machine_id),
            "line_id": str(r.line_id),
            "new_state": r.new_state,
            "previous_state": r.previous_state,
            "event_time": r.event_time.isoformat() if r.event_time else None,
            "operator_id": r.operator_id,
            "notes": r.notes,
        }
        for r in rows
    ]
