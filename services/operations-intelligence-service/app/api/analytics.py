"""Analytics and OEE REST API for S3 operations-intelligence-service."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.analytics import (
    MachineStatusSnapshot,
    MachineDowntimeRecord,
    ProductionCount,
)
from app.oee import compute_oee, OEEResult

router = APIRouter(prefix="/analytics", tags=["Analytics"])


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


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "/machines/{machine_id}/status",
    response_model=MachineStatusResponse,
    summary="Get latest machine status",
)
async def get_machine_status(
    machine_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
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
) -> OEEResponse:
    ppt = planned_production_time_seconds - break_time_seconds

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

    return OEEResponse(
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
) -> OEEResponse:
    ppt = planned_production_time_seconds - break_time_seconds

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

    return OEEResponse(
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
) -> DashboardResponse:
    ppt = planned_production_time_seconds - break_time_seconds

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

    return DashboardResponse(
        line_id=line_id,
        plant_id=plant_id,
        from_time=from_time,
        to_time=to_time,
        machine_statuses=machine_statuses,
        oee=oee_response,
        active_downtime_count=active_downtime_count,
        total_downtime_records=total_downtime_records,
    )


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
