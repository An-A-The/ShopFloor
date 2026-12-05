"""RabbitMQ consumer loop for S5 alert-notification-service."""
import asyncio
import json
import logging

import aio_pika
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.messaging.topology import declare_topology, RETRY_DELAYS_MS
from app.messaging.handlers import handle_event

log = logging.getLogger(__name__)

MAX_RETRIES = 3


async def _route_retry_or_dead(
    channel: aio_pika.abc.AbstractChannel,
    message: aio_pika.abc.AbstractIncomingMessage,
    queue_name: str,
    retry_count: int,
) -> None:
    headers = dict(message.headers or {})
    headers["x-retry-count"] = retry_count
    headers["x-original-queue"] = queue_name

    if retry_count <= MAX_RETRIES:
        delays = list(RETRY_DELAYS_MS.values())
        delay_ms = delays[min(retry_count - 1, len(delays) - 1)]
        target = f"{queue_name}.retry.{delay_ms // 1000}s"
    else:
        target = f"{queue_name}.dead"
        log.error("Routing to dead queue %s after %d attempts", target, retry_count)

    new_msg = aio_pika.Message(
        body=message.body,
        content_type=message.content_type,
        headers=headers,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    await channel.default_exchange.publish(new_msg, routing_key=target)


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
                async with session_factory() as session:
                    await handle_event(session, envelope)
                await message.ack()
            except Exception as exc:
                log.exception("Failed processing message from %s: %s", queue_name, exc)
                try:
                    await _route_retry_or_dead(channel, message, queue_name, retry_count + 1)
                    await message.ack()
                except Exception as route_exc:
                    log.error("Failed to route retry: %s — nacking", route_exc)
                    await message.nack(requeue=False)


async def run_consumers(session_factory: async_sessionmaker, rabbitmq_url: str) -> None:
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
        log.info("S5 alert consumers started")
        await asyncio.gather(
            _consume_queue(session_factory, channel, "sf.alerts.machine"),
            _consume_queue(session_factory, channel, "sf.alerts.quality"),
        )
