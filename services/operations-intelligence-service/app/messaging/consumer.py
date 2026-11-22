"""RabbitMQ consumer for S3 operations-intelligence-service.

Consumes from:
  - fp.intelligence.machine  (machine.state.changed, machine.downtime.started/ended)
  - fp.intelligence.quality  (quality.inspection.completed)

Retry policy: on failure, routes message to the appropriate retry queue with
x-retry-count header; after 3 retries routes to permanent DLQ and acks.
"""

import asyncio
import json
import logging

import aio_pika
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.messaging.topology import declare_topology, RETRY_DELAYS_MS
from app.messaging.handlers import (
    handle_machine_state_changed,
    handle_machine_downtime_started,
    handle_machine_downtime_ended,
    handle_quality_inspection_completed,
)

log = logging.getLogger(__name__)

MAX_RETRIES = 3

HANDLERS = {
    "machine.state.changed": handle_machine_state_changed,
    "machine.downtime.started": handle_machine_downtime_started,
    "machine.downtime.ended": handle_machine_downtime_ended,
    "quality.inspection.completed": handle_quality_inspection_completed,
}


async def _route_to_retry_or_dead(
    channel: aio_pika.abc.AbstractChannel,
    message: aio_pika.abc.AbstractIncomingMessage,
    queue_name: str,
    retry_count: int,
) -> None:
    """Publish failed message to the appropriate retry queue or DLQ."""
    headers = dict(message.headers or {})
    headers["x-retry-count"] = retry_count
    headers["x-original-queue"] = queue_name

    if retry_count <= MAX_RETRIES:
        delays = list(RETRY_DELAYS_MS.values())
        delay_ms = delays[retry_count - 1]
        delay_s = delay_ms // 1000
        target = f"{queue_name}.retry.{delay_s}s"
        log.warning("Routing to retry queue %s (attempt %d)", target, retry_count)
    else:
        target = f"{queue_name}.dead"
        log.error("Routing to dead queue %s after %d attempts", target, retry_count)

    new_message = aio_pika.Message(
        body=message.body,
        content_type=message.content_type,
        headers=headers,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    await channel.default_exchange.publish(new_message, routing_key=target)


async def _consume_queue(
    session_factory: async_sessionmaker,
    channel: aio_pika.abc.AbstractChannel,
    queue_name: str,
) -> None:
    queue = await channel.get_queue(queue_name)
    async with queue.iterator() as it:
        async for message in it:
            retry_count = int((message.headers or {}).get("x-retry-count", 0))
            try:
                envelope = json.loads(message.body)
                event_type: str = envelope.get("event_type", "")
                handler = HANDLERS.get(event_type)

                if handler is None:
                    log.debug("No handler for event_type=%s, discarding", event_type)
                    await message.ack()
                    continue

                async with session_factory() as session:
                    async with session.begin():
                        await handler(session, envelope)

                await message.ack()

            except Exception as exc:
                log.exception("Failed processing message from %s: %s", queue_name, exc)
                try:
                    await _route_to_retry_or_dead(channel, message, queue_name, retry_count + 1)
                    await message.ack()
                except Exception as route_exc:
                    log.error("Failed to route retry: %s — nacking", route_exc)
                    await message.nack(requeue=False)


async def run_consumers(session_factory: async_sessionmaker, rabbitmq_url: str) -> None:
    """Reconnect-loop wrapper for all S3 consumers."""
    while True:
        try:
            await _consumers_inner(session_factory, rabbitmq_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.error("Consumer crashed: %s — retrying in 5s", exc)
            await asyncio.sleep(5)


async def _consumers_inner(session_factory: async_sessionmaker, rabbitmq_url: str) -> None:
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=10)
        await declare_topology(channel)

        log.info("S3 consumers started")
        await asyncio.gather(
            _consume_queue(session_factory, channel, "fp.intelligence.machine"),
            _consume_queue(session_factory, channel, "fp.intelligence.quality"),
        )
