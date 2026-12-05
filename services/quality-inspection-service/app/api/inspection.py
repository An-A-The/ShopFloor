import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.inspection import InspectionBatch, InspectionRecord
from app.models.nonconformance import NC_VALID_TRANSITIONS, NonconformanceRecord
from app.models.outbox import OutboxEvent
from app.schemas import (
    InspectionBatchCreate,
    InspectionBatchListResponse,
    InspectionBatchResponse,
    InspectionResultCreate,
    InspectionRecordResponse,
    NCTransitionRequest,
    NonconformanceCreate,
    NonconformanceResponse,
)
from fp_auth.jwt import require_scope

router = APIRouter(prefix="/inspection-batches", tags=["Inspection Batches"])

_read = Depends(require_scope("quality:read"))
_write = Depends(require_scope("quality:write"))

EXCHANGE = "sf.quality.events"
ROUTING_KEY_INSPECTION = "quality.inspection.completed"
ROUTING_KEY_NC_RAISED = "quality.nonconformance.raised"
ROUTING_KEY_NC_TRANSITIONED = "quality.nonconformance.transitioned"


@router.post(
    "",
    response_model=InspectionBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an inspection batch",
)
async def create_inspection_batch(
    body: InspectionBatchCreate,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> InspectionBatchResponse:
    batch = InspectionBatch(**body.model_dump())
    db.add(batch)
    await db.commit()
    await db.refresh(batch)
    return InspectionBatchResponse.model_validate(batch)


@router.get(
    "",
    response_model=InspectionBatchListResponse,
    summary="List inspection batches",
)
async def list_inspection_batches(
    work_order_id: uuid.UUID | None = Query(None),
    machine_id: uuid.UUID | None = Query(None),
    line_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> InspectionBatchListResponse:
    base_q = select(InspectionBatch)
    count_q = select(func.count()).select_from(InspectionBatch)
    filters = []
    if work_order_id:
        filters.append(InspectionBatch.work_order_id == work_order_id)
    if machine_id:
        filters.append(InspectionBatch.machine_id == machine_id)
    if line_id:
        filters.append(InspectionBatch.line_id == line_id)
    if status_filter:
        filters.append(InspectionBatch.status == status_filter.upper())
    for f in filters:
        base_q = base_q.where(f)
        count_q = count_q.where(f)

    total = (await db.execute(count_q)).scalar_one()
    rows = (
        await db.execute(
            base_q.order_by(InspectionBatch.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return InspectionBatchListResponse(
        items=[InspectionBatchResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{batch_id}",
    response_model=InspectionBatchResponse,
    summary="Get an inspection batch",
)
async def get_inspection_batch(
    batch_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> InspectionBatchResponse:
    row = await db.get(InspectionBatch, batch_id)
    if not row:
        raise HTTPException(status_code=404, detail="Inspection batch not found")
    return InspectionBatchResponse.model_validate(row)


@router.post(
    "/{batch_id}/results",
    response_model=InspectionRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an inspection result to a batch",
)
async def submit_inspection_result(
    batch_id: uuid.UUID,
    body: InspectionResultCreate,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> InspectionRecordResponse:
    batch = await db.get(InspectionBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Inspection batch not found")
    if batch.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Inspection batch is closed")

    record_id = uuid.uuid4()
    record = InspectionRecord(
        id=record_id,
        batch_id=batch_id,
        work_order_id=batch.work_order_id,
        machine_id=batch.machine_id,
        line_id=batch.line_id,
        plant_id=batch.plant_id,
        **body.model_dump(),
    )
    db.add(record)

    # Update batch totals
    batch.total_inspected += body.inspected_quantity
    batch.total_conforming += body.conforming_quantity
    batch.total_nonconforming += body.nonconforming_quantity

    # Outbox: inspection completed event
    now = datetime.now(timezone.utc)
    envelope_id = uuid.uuid4()
    db.add(
        OutboxEvent(
            event_id=envelope_id,
            aggregate_type="InspectionBatch",
            aggregate_id=batch_id,
            event_type="quality.inspection.completed",
            exchange=EXCHANGE,
            routing_key=ROUTING_KEY_INSPECTION,
            payload={
                "event_id": str(envelope_id),
                "event_type": "quality.inspection.completed",
                "occurred_at": now.isoformat(),
                "source_service": "quality-inspection-service",
                "schema_version": "1.0",
                "payload": {
                    "inspection_id": str(record_id),
                    "batch_id": str(batch_id),
                    "work_order_id": str(batch.work_order_id),
                    "machine_id": str(batch.machine_id),
                    "line_id": str(batch.line_id),
                    "plant_id": str(batch.plant_id),
                    "inspected_quantity": body.inspected_quantity,
                    "conforming_quantity": body.conforming_quantity,
                    "nonconforming_quantity": body.nonconforming_quantity,
                    "inspection_time": body.inspection_time.isoformat(),
                },
            },
        )
    )

    await db.commit()
    await db.refresh(record)
    return InspectionRecordResponse.model_validate(record)


@router.post(
    "/{batch_id}/close",
    response_model=InspectionBatchResponse,
    summary="Close an inspection batch",
)
async def close_inspection_batch(
    batch_id: uuid.UUID,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> InspectionBatchResponse:
    batch = await db.get(InspectionBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Inspection batch not found")
    if batch.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Batch is already closed")
    batch.status = "CLOSED"
    batch.closed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(batch)
    return InspectionBatchResponse.model_validate(batch)


# ── Nonconformance routes ─────────────────────────────────────────────────────

nc_router = APIRouter(prefix="/nonconformances", tags=["Nonconformances"])


@nc_router.post(
    "/inspection-records/{record_id}",
    response_model=NonconformanceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Raise a nonconformance against an inspection record",
)
async def raise_nonconformance(
    record_id: uuid.UUID,
    body: NonconformanceCreate,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> NonconformanceResponse:
    record = await db.get(InspectionRecord, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Inspection record not found")

    nc_id = uuid.uuid4()
    nc = NonconformanceRecord(
        id=nc_id,
        inspection_record_id=record_id,
        work_order_id=record.work_order_id,
        machine_id=record.machine_id,
        line_id=record.line_id,
        plant_id=record.plant_id,
        **body.model_dump(),
    )
    db.add(nc)

    # Outbox: NC raised event
    now = datetime.now(timezone.utc)
    envelope_id = uuid.uuid4()
    db.add(
        OutboxEvent(
            event_id=envelope_id,
            aggregate_type="NonconformanceRecord",
            aggregate_id=nc_id,
            event_type="quality.nonconformance.raised",
            exchange=EXCHANGE,
            routing_key=ROUTING_KEY_NC_RAISED,
            payload={
                "event_id": str(envelope_id),
                "event_type": "quality.nonconformance.raised",
                "occurred_at": now.isoformat(),
                "source_service": "quality-inspection-service",
                "schema_version": "1.0",
                "payload": {
                    "nc_id": str(nc_id),
                    "inspection_id": str(record_id),
                    "work_order_id": str(record.work_order_id),
                    "machine_id": str(record.machine_id),
                    "line_id": str(record.line_id),
                    "plant_id": str(record.plant_id),
                    "defect_code": body.defect_code,
                    "defect_category": body.defect_category,
                    "severity": body.severity,
                    "quantity_affected": body.quantity_affected,
                    "detected_at": body.detected_at.isoformat(),
                },
            },
        )
    )

    await db.commit()
    await db.refresh(nc)
    return NonconformanceResponse.model_validate(nc)


@nc_router.get(
    "/{nc_id}",
    response_model=NonconformanceResponse,
    summary="Get a nonconformance record",
)
async def get_nonconformance(
    nc_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> NonconformanceResponse:
    row = await db.get(NonconformanceRecord, nc_id)
    if not row:
        raise HTTPException(status_code=404, detail="Nonconformance not found")
    return NonconformanceResponse.model_validate(row)


@nc_router.post(
    "/{nc_id}/transition",
    response_model=NonconformanceResponse,
    summary="Advance NC lifecycle (OPEN → UNDER_REVIEW → DISPOSITIONED)",
)
async def transition_nonconformance(
    nc_id: uuid.UUID,
    body: NCTransitionRequest,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> NonconformanceResponse:
    nc = await db.get(NonconformanceRecord, nc_id)
    if not nc:
        raise HTTPException(status_code=404, detail="Nonconformance not found")

    allowed = NC_VALID_TRANSITIONS.get(nc.status, set())
    if body.target_status not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot transition from {nc.status} to {body.target_status}. Allowed: {sorted(allowed) or 'none'}",
        )

    now = datetime.now(timezone.utc)
    nc.status = body.target_status

    if body.target_status == "UNDER_REVIEW":
        nc.reviewed_by = body.actor
        nc.reviewed_at = now
    elif body.target_status == "DISPOSITIONED":
        nc.dispositioned_by = body.actor
        nc.dispositioned_at = now
        nc.disposition_outcome = body.disposition_outcome
        nc.disposition_notes = body.disposition_notes

    # Outbox: NC transitioned event
    envelope_id = uuid.uuid4()
    db.add(
        OutboxEvent(
            event_id=envelope_id,
            aggregate_type="NonconformanceRecord",
            aggregate_id=nc_id,
            event_type="quality.nonconformance.transitioned",
            exchange=EXCHANGE,
            routing_key=ROUTING_KEY_NC_TRANSITIONED,
            payload={
                "event_id": str(envelope_id),
                "event_type": "quality.nonconformance.transitioned",
                "occurred_at": now.isoformat(),
                "source_service": "quality-inspection-service",
                "schema_version": "1.0",
                "payload": {
                    "nc_id": str(nc_id),
                    "new_status": body.target_status,
                    "actor": body.actor,
                    "disposition_outcome": body.disposition_outcome,
                },
            },
        )
    )

    await db.commit()
    await db.refresh(nc)
    return NonconformanceResponse.model_validate(nc)


@nc_router.get(
    "",
    response_model=list[NonconformanceResponse],
    summary="List nonconformances",
)
async def list_nonconformances(
    work_order_id: uuid.UUID | None = Query(None),
    machine_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[NonconformanceResponse]:
    q = select(NonconformanceRecord)
    if work_order_id:
        q = q.where(NonconformanceRecord.work_order_id == work_order_id)
    if machine_id:
        q = q.where(NonconformanceRecord.machine_id == machine_id)
    if status_filter:
        q = q.where(NonconformanceRecord.status == status_filter.upper())
    q = q.order_by(NonconformanceRecord.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(q)).scalars().all()
    return [NonconformanceResponse.model_validate(r) for r in rows]
