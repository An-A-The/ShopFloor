"""REST endpoints for managing alert rules and viewing notification history."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.alert import AlertNotification, AlertRule
from app.schemas import (
    AlertNotificationResponse,
    AlertRuleCreate,
    AlertRuleResponse,
    AlertRuleUpdate,
)
from fp_auth.jwt import require_scope

router = APIRouter(tags=["Alerts"])

_read = Depends(require_scope("alerts:read"))
_manage = Depends(require_scope("alerts:manage"))


# ── Alert Rules ───────────────────────────────────────────────────────────────

@router.get("/alert-rules", response_model=list[AlertRuleResponse], summary="List all alert rules")
async def list_alert_rules(
    is_active: bool | None = Query(None, description="Filter by active/inactive"),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[AlertRuleResponse]:
    q = select(AlertRule).order_by(AlertRule.created_at.desc())
    if is_active is not None:
        q = q.where(AlertRule.is_active == is_active)
    rows = (await db.execute(q)).scalars().all()
    return [AlertRuleResponse.model_validate(r) for r in rows]


@router.post("/alert-rules", response_model=AlertRuleResponse, status_code=201, summary="Create an alert rule")
async def create_alert_rule(
    body: AlertRuleCreate,
    _: object = _manage,
    db: AsyncSession = Depends(get_db),
) -> AlertRuleResponse:
    rule = AlertRule(
        name=body.name,
        description=body.description,
        event_type=body.event_type,
        condition_key=body.condition_key,
        condition_value=body.condition_value,
        webhook_url=body.webhook_url,
        is_active=body.is_active,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return AlertRuleResponse.model_validate(rule)


@router.get("/alert-rules/{rule_id}", response_model=AlertRuleResponse, summary="Get a rule by ID")
async def get_alert_rule(
    rule_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> AlertRuleResponse:
    rule = await db.get(AlertRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    return AlertRuleResponse.model_validate(rule)


@router.patch("/alert-rules/{rule_id}", response_model=AlertRuleResponse, summary="Update a rule")
async def update_alert_rule(
    rule_id: uuid.UUID,
    body: AlertRuleUpdate,
    _: object = _manage,
    db: AsyncSession = Depends(get_db),
) -> AlertRuleResponse:
    rule = await db.get(AlertRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(rule, field, value)
    await db.commit()
    await db.refresh(rule)
    return AlertRuleResponse.model_validate(rule)


@router.delete("/alert-rules/{rule_id}", status_code=204, summary="Delete a rule")
async def delete_alert_rule(
    rule_id: uuid.UUID,
    _: object = _manage,
    db: AsyncSession = Depends(get_db),
) -> None:
    rule = await db.get(AlertRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    await db.delete(rule)
    await db.commit()


# ── Notification History ──────────────────────────────────────────────────────

@router.get(
    "/notifications",
    response_model=list[AlertNotificationResponse],
    summary="List notification delivery history",
)
async def list_notifications(
    rule_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None, description="DELIVERED or FAILED"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> list[AlertNotificationResponse]:
    q = select(AlertNotification).order_by(AlertNotification.created_at.desc())
    if rule_id:
        q = q.where(AlertNotification.rule_id == rule_id)
    if status:
        q = q.where(AlertNotification.status == status.upper())
    q = q.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(q)).scalars().all()
    return [AlertNotificationResponse.model_validate(r) for r in rows]


@router.get(
    "/notifications/{notification_id}",
    response_model=AlertNotificationResponse,
    summary="Get a notification by ID",
)
async def get_notification(
    notification_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> AlertNotificationResponse:
    n = await db.get(AlertNotification, notification_id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    return AlertNotificationResponse.model_validate(n)
