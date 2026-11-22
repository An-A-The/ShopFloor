"""Outbox relay: polls outbox_events and publishes to RabbitMQ with publisher confirms.

Guarantees:
- SELECT ... FOR UPDATE SKIP LOCKED so multiple relay instances don't double-publish.
- mandatory=True so unroutable messages are detected immediately.
- Status set to PUBLISHED only after broker ACK; FAILED after 3 attempts or unroutable.
- Retry delays: attempt 1→5s, attempt 2→30s, attempt 3→120s, attempt 4→FAILED.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone, timedelta

import aio_pika
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.outbox import OutboxEvent
from app.messaging.topology import declare_topology

log = logging.getLogger(__name__)

POLL_INTERVAL = 2  # seconds between polls
BATCH_SIZE = 10
MAX_ATTEMPTS = 3
RETRY_DELAYS = {1: 5, 2: 30, 3: 120}


async def run_relay(session_factory: async_sessionmaker, rabbitmq_url: str) -> None:
    """Reconnect-loop wrapper — restarts the inner relay if any exception is raised."""
    while True:
        try:
            await _relay_inner(session_factory, rabbitmq_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.error("Relay crashed: %s — retrying in 5s", exc)
            await asyncio.sleep(5)


async def _relay_inner(session_factory: async_sessionmaker, rabbitmq_url: str) -> None:
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        # Publisher-confirm mode on the channel
        channel = await connection.channel(publisher_confirms=True)
        await declare_topology(channel)

        # Cache declared exchanges by name so we reuse them
        exchange_cache: dict[str, aio_pika.abc.AbstractExchange] = {}

        log.info("Outbox relay started")

        while True:
            await _poll_once(session_factory, channel, exchange_cache)
            await asyncio.sleep(POLL_INTERVAL)


async def _poll_once(
    session_factory: async_sessionmaker,
    channel: aio_pika.abc.AbstractChannel,
    exchange_cache: dict[str, aio_pika.abc.AbstractExchange],
) -> None:
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                select(OutboxEvent)
                .where(
                    OutboxEvent.status == "PENDING",
                    or_(
                        OutboxEvent.next_attempt_at.is_(None),
                        OutboxEvent.next_attempt_at <= now,
                    ),
                )
                .order_by(OutboxEvent.created_at)
                .limit(BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )
            events = list(result.scalars().all())

            if not events:
                return

            for event in events:
                await _publish_event(session, channel, exchange_cache, event, now)

            # Commit releases the FOR UPDATE locks and persists all status changes.
            # session.begin() context manager commits on clean exit.


async def _publish_event(
    session: AsyncSession,
    channel: aio_pika.abc.AbstractChannel,
    exchange_cache: dict[str, aio_pika.abc.AbstractExchange],
    event: OutboxEvent,
    now: datetime,
) -> None:
    if event.exchange not in exchange_cache:
        exchange_cache[event.exchange] = await channel.get_exchange(event.exchange)

    exchange = exchange_cache[event.exchange]
    body = json.dumps(event.payload).encode()
    message = aio_pika.Message(
        body=body,
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        message_id=str(event.event_id),
    )

    try:
        await exchange.publish(message, routing_key=event.routing_key, mandatory=True)
        event.status = "PUBLISHED"
        event.published_at = now
        log.debug("Published event %s (%s)", event.event_id, event.event_type)

    except aio_pika.exceptions.MessageProcessError as exc:
        # Unroutable — no bound queue; treat as permanent failure
        log.error("Unroutable event %s: %s", event.event_id, exc)
        event.status = "FAILED"
        event.last_error = f"Unroutable: {exc}"

    except Exception as exc:
        event.attempts = (event.attempts or 0) + 1
        event.last_error = str(exc)[:500]
        if event.attempts >= MAX_ATTEMPTS:
            event.status = "FAILED"
            log.warning("Event %s failed permanently after %d attempts", event.event_id, event.attempts)
        else:
            delay = RETRY_DELAYS.get(event.attempts, 120)
            event.next_attempt_at = now + timedelta(seconds=delay)
            log.warning("Event %s attempt %d failed, retry in %ds", event.event_id, event.attempts, delay)
