"""Incident management REST API for S4."""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.incident import (
    Incident,
    CorrectiveAction,
    IncidentAuditHistory,
    INCIDENT_VALID_TRANSITIONS,
    INCIDENT_SEVERITIES,
    CA_STATUSES,
)
from fp_auth.jwt import require_scope

router = APIRouter(prefix="/incidents", tags=["Incidents"])

_read = Depends(require_scope("incidents:read"))
_write = Depends(require_scope("incidents:write"))


# ── Schemas ───────────────────────────────────────────────────────────────────

class IncidentResponse(BaseModel):
    id: uuid.UUID
    idempotency_key: str
    source_event_id: str
    source_service: str
    incident_type: str
    title: str
    description: str | None
    severity: str
    status: str
    machine_id: uuid.UUID | None
    line_id: uuid.UUID | None
    plant_id: uuid.UUID | None
    assigned_to: str | None
    opened_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IncidentListResponse(BaseModel):
    items: list[IncidentResponse]
    total: int
    page: int
    page_size: int


class TransitionRequest(BaseModel):
    target_status: str
    actor: str | None = None
    notes: str | None = None


class AssignRequest(BaseModel):
    assigned_to: str
    actor: str | None = None


class CorrectiveActionCreate(BaseModel):
    action_type: str
    description: str
    assigned_to: str | None = None
    due_date: datetime | None = None


class CorrectiveActionResponse(BaseModel):
    id: uuid.UUID
    incident_id: uuid.UUID
    action_type: str
    description: str
    assigned_to: str | None
    due_date: datetime | None
    status: str
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CompleteCARequest(BaseModel):
    actor: str | None = None


class AuditHistoryResponse(BaseModel):
    id: uuid.UUID
    incident_id: uuid.UUID
    action: str
    old_value: str | None
    new_value: str | None
    actor: str | None
    timestamp: datetime

    model_config = {"from_attributes": True}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _add_audit(
    session,
    incident: Incident,
    action: str,
    old_value: str | None = None,
    new_value: str | None = None,
    actor: str | None = None,
) -> None:
    session.add(
        IncidentAuditHistory(
            incident_id=incident.id,
            action=action,
            old_value=old_value,
            new_value=new_value,
            actor=actor,
        )
    )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=IncidentListResponse, summary="List incidents")
async def list_incidents(
    status: str | None = Query(None),
    incident_type: str | None = Query(None),
    machine_id: uuid.UUID | None = Query(None),
    line_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> IncidentListResponse:
    from sqlalchemy import func

    q = select(Incident)
    if status:
        q = q.where(Incident.status == status)
    if incident_type:
        q = q.where(Incident.incident_type == incident_type)
    if machine_id:
        q = q.where(Incident.machine_id == machine_id)
    if line_id:
        q = q.where(Incident.line_id == line_id)

    count_q = select(func.count()).select_from(q.subquery())
    total = int((await db.execute(count_q)).scalar() or 0)

    q = q.order_by(Incident.opened_at.desc()).offset((page - 1) * page_size).limit(page_size)
    items = (await db.execute(q)).scalars().all()

    return IncidentListResponse(
        items=[IncidentResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{incident_id}", response_model=IncidentResponse, summary="Get incident by ID")
async def get_incident(
    incident_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> IncidentResponse:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return IncidentResponse.model_validate(incident)


@router.post(
    "/{incident_id}/transition",
    response_model=IncidentResponse,
    summary="Transition incident status",
)
async def transition_incident(
    incident_id: uuid.UUID,
    body: TransitionRequest,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> IncidentResponse:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    allowed = INCIDENT_VALID_TRANSITIONS.get(incident.status, set())
    if body.target_status not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot transition from {incident.status} to {body.target_status}. Allowed: {sorted(allowed) or 'none'}",
        )

    old_status = incident.status
    incident.status = body.target_status
    incident.updated_at = datetime.now(timezone.utc)

    now = datetime.now(timezone.utc)
    if body.target_status == "RESOLVED":
        incident.resolved_at = now
    elif body.target_status == "CLOSED":
        incident.closed_at = now

    _add_audit(db, incident, "STATUS_TRANSITION", old_status, body.target_status, body.actor)
    if body.notes:
        _add_audit(db, incident, "NOTES", None, body.notes, body.actor)

    await db.commit()
    await db.refresh(incident)
    return IncidentResponse.model_validate(incident)


@router.post(
    "/{incident_id}/assign",
    response_model=IncidentResponse,
    summary="Assign incident to a person",
)
async def assign_incident(
    incident_id: uuid.UUID,
    body: AssignRequest,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> IncidentResponse:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    old_assigned = incident.assigned_to
    incident.assigned_to = body.assigned_to
    incident.updated_at = datetime.now(timezone.utc)

    _add_audit(db, incident, "ASSIGNMENT", old_assigned, body.assigned_to, body.actor)

    await db.commit()
    await db.refresh(incident)
    return IncidentResponse.model_validate(incident)


@router.get(
    "/{incident_id}/corrective-actions",
    response_model=list[CorrectiveActionResponse],
    summary="List corrective actions for an incident",
)
async def list_corrective_actions(
    incident_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[CorrectiveActionResponse]:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    q = select(CorrectiveAction).where(CorrectiveAction.incident_id == incident_id).order_by(CorrectiveAction.created_at)
    rows = (await db.execute(q)).scalars().all()
    return [CorrectiveActionResponse.model_validate(r) for r in rows]


@router.post(
    "/{incident_id}/corrective-actions",
    response_model=CorrectiveActionResponse,
    status_code=201,
    summary="Add a corrective action to an incident",
)
async def create_corrective_action(
    incident_id: uuid.UUID,
    body: CorrectiveActionCreate,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> CorrectiveActionResponse:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    if incident.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Cannot add corrective actions to a CLOSED incident")

    ca_id = uuid.uuid4()
    ca = CorrectiveAction(
        id=ca_id,
        incident_id=incident_id,
        action_type=body.action_type,
        description=body.description,
        assigned_to=body.assigned_to,
        due_date=body.due_date,
    )
    db.add(ca)

    _add_audit(db, incident, "CORRECTIVE_ACTION_ADDED", None, str(ca_id), None)

    await db.commit()
    await db.refresh(ca)
    return CorrectiveActionResponse.model_validate(ca)


@router.post(
    "/{incident_id}/corrective-actions/{ca_id}/complete",
    response_model=CorrectiveActionResponse,
    summary="Mark a corrective action as completed",
)
async def complete_corrective_action(
    incident_id: uuid.UUID,
    ca_id: uuid.UUID,
    body: CompleteCARequest,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> CorrectiveActionResponse:
    ca = await db.get(CorrectiveAction, ca_id)
    if not ca or ca.incident_id != incident_id:
        raise HTTPException(status_code=404, detail="Corrective action not found")
    if ca.status != "OPEN":
        raise HTTPException(status_code=409, detail=f"Corrective action is already {ca.status}")

    ca.status = "COMPLETED"
    ca.completed_at = datetime.now(timezone.utc)
    ca.updated_at = datetime.now(timezone.utc)

    incident = await db.get(Incident, incident_id)
    if incident:
        _add_audit(db, incident, "CORRECTIVE_ACTION_COMPLETED", "OPEN", "COMPLETED", body.actor)

    await db.commit()
    await db.refresh(ca)
    return CorrectiveActionResponse.model_validate(ca)


@router.get(
    "/{incident_id}/audit-history",
    response_model=list[AuditHistoryResponse],
    summary="Get audit history for an incident",
)
async def get_audit_history(
    incident_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[AuditHistoryResponse]:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    q = (
        select(IncidentAuditHistory)
        .where(IncidentAuditHistory.incident_id == incident_id)
        .order_by(IncidentAuditHistory.timestamp)
    )
    rows = (await db.execute(q)).scalars().all()
    return [AuditHistoryResponse.model_validate(r) for r in rows]
