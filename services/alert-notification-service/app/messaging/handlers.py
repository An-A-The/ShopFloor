"""Event handlers for S5: evaluate alert rules and fire webhook notifications."""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import AlertNotification, AlertRule
from app.notifications.webhook import deliver_webhook

log = logging.getLogger(__name__)


def _condition_matches(rule: AlertRule, payload: dict) -> bool:
    if rule.condition_key is None:
        return True
    actual = payload.get(rule.condition_key)
    return str(actual) == rule.condition_value


async def handle_event(session: AsyncSession, envelope: dict) -> None:
    event_type: str = envelope.get("event_type", "")
    inner_payload: dict = envelope.get("payload", {})

    rules_result = await session.execute(
        select(AlertRule).where(
            AlertRule.event_type == event_type,
            AlertRule.is_active == True,  # noqa: E712
        )
    )
    rules = rules_result.scalars().all()

    if not rules:
        return

    now = datetime.now(timezone.utc)
    notification_payload = {
        "source": "shop-floor",
        "event_type": event_type,
        "occurred_at": envelope.get("occurred_at"),
        "payload": inner_payload,
    }

    for rule in rules:
        if not _condition_matches(rule, inner_payload):
            continue

        success, error = await deliver_webhook(rule.webhook_url, notification_payload)

        notification = AlertNotification(
            rule_id=rule.id,
            event_type=event_type,
            event_payload=envelope,
            webhook_url=rule.webhook_url,
            status="DELIVERED" if success else "FAILED",
            attempts=1,
            error_message=error,
            delivered_at=now if success else None,
        )
        session.add(notification)
        log.info(
            "Alert rule '%s' fired for %s — %s",
            rule.name,
            event_type,
            "DELIVERED" if success else f"FAILED: {error}",
        )

    await session.commit()
