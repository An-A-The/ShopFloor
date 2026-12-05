"""Analytics and OEE REST API for S3 operations-intelligence-service."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import cache_get, cache_set
from app.database import get_db
from app.grpc_client import get_machine_ideal_cycle_time, list_machine_ideal_cycle_times
from app.models.analytics import (
    MachineStatusSnapshot,
    MachineDowntimeRecord,
    ProductionCount,
)
from app.oee import compute_oee, OEEResult
from fp_auth.jwt import require_scope
from fp_auth.rate_limit import rate_limit

router = APIRouter(prefix="/analytics", tags=["Analytics"])

_read = Depends(require_scope("intelligence:read"))
_rl_analytics = rate_limit(limit=10, window_seconds=60, category="analytics")


# ── Response schemas ──────────────────────────────────────────────────────────

class MachineStatusResponse(BaseModel):
    machine_id: uuid.UUID
    line_id: uuid.UUID
    plant_id: uuid.UUID
    current_state: str
    state_entered_at: datetime | None
    updated_at: datetime

    model_config = {"from_attributes": True}


class OEEResponse(BaseModel):
    machine_id: uuid.UUID | None = None
    line_id: uuid.UUID | None = None
    from_time: datetime
    to_time: datetime
    planned_production_time_seconds: float
    total_downtime_seconds: float
    run_time_seconds: float
    availability: float | None
    performance: float | None
    quality: float | None
    oee: float | None
    total_pieces: int
    good_pieces: int
    data_quality: str


class DowntimeRecord(BaseModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    line_id: uuid.UUID
    downtime_reason_code: str | None
    downtime_category: str | None
    started_at: datetime
    ended_at: datetime | None

    model_config = {"from_attributes": True}


class DashboardResponse(BaseModel):
    line_id: uuid.UUID
    plant_id: uuid.UUID
    from_time: datetime
    to_time: datetime
    machine_statuses: list[MachineStatusResponse]
    oee: OEEResponse
    active_downtime_count: int
    total_downtime_records: int


class MachineOEEEntry(BaseModel):
    machine_id: uuid.UUID
    ideal_cycle_time_seconds: float | None
    ict_source: str
    total_downtime_seconds: float
    run_time_seconds: float
    availability: float | None
    performance: float | None
    quality: float | None
    oee: float | None
    total_pieces: int
    good_pieces: int
    data_quality: str


class FleetOEEResponse(BaseModel):
    line_id: uuid.UUID
    from_time: datetime
    to_time: datetime
    planned_production_time_seconds: float
    machines: list[MachineOEEEntry]


# ── Cache helpers ─────────────────────────────────────────────────────────────

def _oee_cache_key(prefix: str, entity_id: uuid.UUID, from_time: datetime, to_time: datetime, ppt: float) -> str:
    return f"{prefix}:{entity_id}:{from_time.isoformat()}:{to_time.isoformat()}:{ppt:.0f}"


def _oee_ttl(to_time: datetime) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
    return 30 if to_time > cutoff else 300


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "/machines/{machine_id}/status",
    response_model=MachineStatusResponse,
    summary="Get latest machine status",
)
async def get_machine_status(
    machine_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: object = _read,
) -> MachineStatusResponse:
    snapshot = await db.get(MachineStatusSnapshot, machine_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="No status recorded for this machine")
    return MachineStatusResponse.model_validate(snapshot)


@router.get(
    "/machines/{machine_id}/oee",
    response_model=OEEResponse,
    summary="Compute OEE for a machine over a time window",
)
async def get_machine_oee(
    machine_id: uuid.UUID,
    from_time: datetime = Query(..., description="Window start (ISO 8601)"),
    to_time: datetime = Query(..., description="Window end (ISO 8601)"),
    planned_production_time_seconds: float = Query(..., gt=0, description="Scheduled production time in seconds"),
    break_time_seconds: float = Query(0, ge=0, description="Planned break time to subtract from scheduled"),
    ideal_cycle_time_seconds: float | None = Query(None, gt=0, description="Ideal cycle time per piece"),
    db: AsyncSession = Depends(get_db),
    _: object = _read,
    _rl: object = _rl_analytics,  # noqa: ARG001
) -> Any:
    ppt = planned_production_time_seconds - break_time_seconds

    cache_key = _oee_cache_key("oee:machine", machine_id, from_time, to_time, ppt)
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    if ideal_cycle_time_seconds is None:
        ideal_cycle_time_seconds = await get_machine_ideal_cycle_time(str(machine_id))

    # Total downtime for this machine in the window
    dt_result = await db.execute(
        select(
            func.coalesce(
                func.sum(
                    func.extract(
                        "epoch",
                        func.coalesce(MachineDowntimeRecord.ended_at, func.now())
                        - MachineDowntimeRecord.started_at,
                    )
                ),
                0.0,
            )
        ).where(
            MachineDowntimeRecord.machine_id == machine_id,
            MachineDowntimeRecord.started_at >= from_time,
            MachineDowntimeRecord.started_at < to_time,
        )
    )
    total_downtime: float = float(dt_result.scalar() or 0.0)

    # Production counts for this machine in the window
    pc_result = await db.execute(
        select(
            func.coalesce(func.sum(ProductionCount.total_inspected), 0),
            func.coalesce(func.sum(ProductionCount.total_conforming), 0),
        ).where(
            ProductionCount.machine_id == machine_id,
            ProductionCount.inspection_time >= from_time,
            ProductionCount.inspection_time < to_time,
        )
    )
    row = pc_result.one()
    total_pieces = int(row[0])
    good_pieces = int(row[1])

    result = compute_oee(ppt, total_downtime, total_pieces, good_pieces, ideal_cycle_time_seconds)

    response = OEEResponse(
        machine_id=machine_id,
        from_time=from_time,
        to_time=to_time,
        planned_production_time_seconds=result.planned_production_time_seconds,
        total_downtime_seconds=result.total_downtime_seconds,
        run_time_seconds=result.run_time_seconds,
        availability=result.availability,
        performance=result.performance,
        quality=result.quality,
        oee=result.oee,
        total_pieces=result.total_pieces,
        good_pieces=result.good_pieces,
        data_quality=result.data_quality,
    )
    payload = response.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=_oee_ttl(to_time))
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})


@router.get(
    "/lines/{line_id}/oee",
    response_model=OEEResponse,
    summary="Compute OEE for a production line (sums underlying quantities — never averages percentages)",
)
async def get_line_oee(
    line_id: uuid.UUID,
    from_time: datetime = Query(..., description="Window start (ISO 8601)"),
    to_time: datetime = Query(..., description="Window end (ISO 8601)"),
    planned_production_time_seconds: float = Query(..., gt=0),
    break_time_seconds: float = Query(0, ge=0),
    ideal_cycle_time_seconds: float | None = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
    _: object = _read,
    _rl: object = _rl_analytics,  # noqa: ARG001
) -> Any:
    ppt = planned_production_time_seconds - break_time_seconds

    cache_key = _oee_cache_key("oee:line", line_id, from_time, to_time, ppt)
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    dt_result = await db.execute(
        select(
            func.coalesce(
                func.sum(
                    func.extract(
                        "epoch",
                        func.coalesce(MachineDowntimeRecord.ended_at, func.now())
                        - MachineDowntimeRecord.started_at,
                    )
                ),
                0.0,
            )
        ).where(
            MachineDowntimeRecord.line_id == line_id,
            MachineDowntimeRecord.started_at >= from_time,
            MachineDowntimeRecord.started_at < to_time,
        )
    )
    total_downtime = float(dt_result.scalar() or 0.0)

    pc_result = await db.execute(
        select(
            func.coalesce(func.sum(ProductionCount.total_inspected), 0),
            func.coalesce(func.sum(ProductionCount.total_conforming), 0),
        ).where(
            ProductionCount.line_id == line_id,
            ProductionCount.inspection_time >= from_time,
            ProductionCount.inspection_time < to_time,
        )
    )
    row = pc_result.one()
    total_pieces = int(row[0])
    good_pieces = int(row[1])

    result = compute_oee(ppt, total_downtime, total_pieces, good_pieces, ideal_cycle_time_seconds)

    response = OEEResponse(
        line_id=line_id,
        from_time=from_time,
        to_time=to_time,
        planned_production_time_seconds=result.planned_production_time_seconds,
        total_downtime_seconds=result.total_downtime_seconds,
        run_time_seconds=result.run_time_seconds,
        availability=result.availability,
        performance=result.performance,
        quality=result.quality,
        oee=result.oee,
        total_pieces=result.total_pieces,
        good_pieces=result.good_pieces,
        data_quality=result.data_quality,
    )
    payload = response.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=_oee_ttl(to_time))
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})


@router.get(
    "/lines/{line_id}/dashboard",
    response_model=DashboardResponse,
    summary="Line-level dashboard: machine statuses + OEE + downtime summary",
)
async def get_line_dashboard(
    line_id: uuid.UUID,
    from_time: datetime = Query(...),
    to_time: datetime = Query(...),
    planned_production_time_seconds: float = Query(..., gt=0),
    break_time_seconds: float = Query(0, ge=0),
    ideal_cycle_time_seconds: float | None = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
    _: object = _read,
    _rl: object = _rl_analytics,  # noqa: ARG001
) -> Any:
    ppt = planned_production_time_seconds - break_time_seconds

    cache_key = _oee_cache_key("dashboard:line", line_id, from_time, to_time, ppt)
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    # Machine statuses for this line
    snapshots_result = await db.execute(
        select(MachineStatusSnapshot).where(MachineStatusSnapshot.line_id == line_id)
    )
    snapshots = snapshots_result.scalars().all()
    if not snapshots:
        raise HTTPException(status_code=404, detail="No machine data recorded for this line")

    plant_id = snapshots[0].plant_id

    machine_statuses = [MachineStatusResponse.model_validate(s) for s in snapshots]

    # OEE (line-level, same logic as /lines/{line_id}/oee)
    dt_result = await db.execute(
        select(
            func.coalesce(
                func.sum(
                    func.extract(
                        "epoch",
                        func.coalesce(MachineDowntimeRecord.ended_at, func.now())
                        - MachineDowntimeRecord.started_at,
                    )
                ),
                0.0,
            )
        ).where(
            MachineDowntimeRecord.line_id == line_id,
            MachineDowntimeRecord.started_at >= from_time,
            MachineDowntimeRecord.started_at < to_time,
        )
    )
    total_downtime = float(dt_result.scalar() or 0.0)

    pc_result = await db.execute(
        select(
            func.coalesce(func.sum(ProductionCount.total_inspected), 0),
            func.coalesce(func.sum(ProductionCount.total_conforming), 0),
        ).where(
            ProductionCount.line_id == line_id,
            ProductionCount.inspection_time >= from_time,
            ProductionCount.inspection_time < to_time,
        )
    )
    row = pc_result.one()
    total_pieces = int(row[0])
    good_pieces = int(row[1])

    oee_result = compute_oee(ppt, total_downtime, total_pieces, good_pieces, ideal_cycle_time_seconds)

    # Active downtime count (open periods)
    active_dt_result = await db.execute(
        select(func.count()).where(
            MachineDowntimeRecord.line_id == line_id,
            MachineDowntimeRecord.ended_at.is_(None),
        )
    )
    active_downtime_count = int(active_dt_result.scalar() or 0)

    # Total downtime records in window
    total_dt_result = await db.execute(
        select(func.count()).where(
            MachineDowntimeRecord.line_id == line_id,
            MachineDowntimeRecord.started_at >= from_time,
            MachineDowntimeRecord.started_at < to_time,
        )
    )
    total_downtime_records = int(total_dt_result.scalar() or 0)

    oee_response = OEEResponse(
        line_id=line_id,
        from_time=from_time,
        to_time=to_time,
        planned_production_time_seconds=oee_result.planned_production_time_seconds,
        total_downtime_seconds=oee_result.total_downtime_seconds,
        run_time_seconds=oee_result.run_time_seconds,
        availability=oee_result.availability,
        performance=oee_result.performance,
        quality=oee_result.quality,
        oee=oee_result.oee,
        total_pieces=oee_result.total_pieces,
        good_pieces=oee_result.good_pieces,
        data_quality=oee_result.data_quality,
    )

    response = DashboardResponse(
        line_id=line_id,
        plant_id=plant_id,
        from_time=from_time,
        to_time=to_time,
        machine_statuses=machine_statuses,
        oee=oee_response,
        active_downtime_count=active_downtime_count,
        total_downtime_records=total_downtime_records,
    )
    payload = response.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=30)
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})


@router.get(
    "/machines/{machine_id}/downtime",
    response_model=list[DowntimeRecord],
    summary="List downtime records for a machine",
)
async def list_machine_downtime(
    machine_id: uuid.UUID,
    from_time: datetime | None = Query(None),
    to_time: datetime | None = Query(None),
    open_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: object = _read,
) -> list[DowntimeRecord]:
    q = select(MachineDowntimeRecord).where(MachineDowntimeRecord.machine_id == machine_id)
    if from_time:
        q = q.where(MachineDowntimeRecord.started_at >= from_time)
    if to_time:
        q = q.where(MachineDowntimeRecord.started_at < to_time)
    if open_only:
        q = q.where(MachineDowntimeRecord.ended_at.is_(None))
    q = q.order_by(MachineDowntimeRecord.started_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(q)).scalars().all()
    return [DowntimeRecord.model_validate(r) for r in rows]


@router.get(
    "/fleet/oee",
    response_model=FleetOEEResponse,
    summary="Compute OEE for every machine on a production line (gRPC-powered)",
    description=(
        "Fetches all machine configs for the line from S1 via gRPC (ListMachineConfigs), "
        "then computes OEE per machine using ideal_cycle_time_seconds sourced from S1. "
        "Callers only need to supply the time window and planned production time — "
        "no per-machine configuration knowledge required."
    ),
)
async def get_fleet_oee(
    line_id: uuid.UUID,
    from_time: datetime = Query(..., description="Window start (ISO 8601)"),
    to_time: datetime = Query(..., description="Window end (ISO 8601)"),
    planned_production_time_seconds: float = Query(..., gt=0, description="Scheduled production time in seconds"),
    break_time_seconds: float = Query(0, ge=0, description="Planned break time"),
    db: AsyncSession = Depends(get_db),
    _: object = _read,
    _rl: object = _rl_analytics,  # noqa: ARG001
) -> Any:
    ppt = planned_production_time_seconds - break_time_seconds

    cache_key = _oee_cache_key("fleet:oee", line_id, from_time, to_time, ppt)
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    # Fetch machine configs (including ideal_cycle_time_seconds) from S1 via gRPC
    ict_map = await list_machine_ideal_cycle_times(str(line_id))

    # Get all machines that have any snapshot for this line
    snapshots_result = await db.execute(
        select(MachineStatusSnapshot.machine_id).where(
            MachineStatusSnapshot.line_id == line_id
        )
    )
    machine_ids = [row[0] for row in snapshots_result.all()]

    if not machine_ids:
        raise HTTPException(status_code=404, detail="No machine data recorded for this line")

    entries: list[MachineOEEEntry] = []
    for mid in machine_ids:
        mid_str = str(mid)
        ict = ict_map.get(mid_str)
        ict_source = "grpc" if mid_str in ict_map else "none"

        # Downtime
        dt_result = await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        func.extract(
                            "epoch",
                            func.coalesce(MachineDowntimeRecord.ended_at, func.now())
                            - MachineDowntimeRecord.started_at,
                        )
                    ),
                    0.0,
                )
            ).where(
                MachineDowntimeRecord.machine_id == mid,
                MachineDowntimeRecord.started_at >= from_time,
                MachineDowntimeRecord.started_at < to_time,
            )
        )
        total_downtime = float(dt_result.scalar() or 0.0)

        # Production counts
        pc_result = await db.execute(
            select(
                func.coalesce(func.sum(ProductionCount.total_inspected), 0),
                func.coalesce(func.sum(ProductionCount.total_conforming), 0),
            ).where(
                ProductionCount.machine_id == mid,
                ProductionCount.inspection_time >= from_time,
                ProductionCount.inspection_time < to_time,
            )
        )
        pc_row = pc_result.one()
        total_pieces = int(pc_row[0])
        good_pieces = int(pc_row[1])

        oee = compute_oee(ppt, total_downtime, total_pieces, good_pieces, ict)

        entries.append(MachineOEEEntry(
            machine_id=mid,
            ideal_cycle_time_seconds=ict,
            ict_source=ict_source,
            total_downtime_seconds=oee.total_downtime_seconds,
            run_time_seconds=oee.run_time_seconds,
            availability=oee.availability,
            performance=oee.performance,
            quality=oee.quality,
            oee=oee.oee,
            total_pieces=oee.total_pieces,
            good_pieces=oee.good_pieces,
            data_quality=oee.data_quality,
        ))

    response = FleetOEEResponse(
        line_id=line_id,
        from_time=from_time,
        to_time=to_time,
        planned_production_time_seconds=planned_production_time_seconds,
        machines=entries,
    )
    payload = response.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=30)
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})
