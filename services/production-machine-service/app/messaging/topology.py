"""Declare the full FactoryPulse RabbitMQ topology.

All services declare the same topology on startup since declarations are
idempotent — a re-declaration with the same parameters is a no-op.
"""

import logging
from typing import Any

import aio_pika

log = logging.getLogger(__name__)

# ── Exchange names ─────────────────────────────────────────────────────────────
MACHINE_EXCHANGE = "fp.machine.events"
QUALITY_EXCHANGE = "fp.quality.events"
DEAD_EXCHANGE = "fp.dead.letter"

# ── Consumer queue definitions ─────────────────────────────────────────────────
# (name, exchange, routing_key)
CONSUMER_QUEUES = [
    ("fp.intelligence.machine", MACHINE_EXCHANGE, "machine.#"),
    ("fp.intelligence.quality", QUALITY_EXCHANGE, "quality.#"),
    ("fp.incident.downtime", MACHINE_EXCHANGE, "machine.downtime.#"),
    ("fp.incident.nc", QUALITY_EXCHANGE, "quality.nonconformance.#"),
]

# Retry delays in milliseconds per attempt index (1-indexed)
RETRY_DELAYS_MS = {1: 5_000, 2: 30_000, 3: 120_000}


async def declare_topology(channel: aio_pika.abc.AbstractChannel) -> None:
    """Declare all exchanges, queues, and bindings for FactoryPulse."""
    # ── Exchanges ──────────────────────────────────────────────────────────────
    machine_ex = await channel.declare_exchange(
        MACHINE_EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
    )
    quality_ex = await channel.declare_exchange(
        QUALITY_EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
    )
    dead_ex = await channel.declare_exchange(
        DEAD_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True
    )

    exchanges: dict[str, Any] = {
        MACHINE_EXCHANGE: machine_ex,
        QUALITY_EXCHANGE: quality_ex,
    }

    # ── Consumer queues + retry queues + DLQs ─────────────────────────────────
    for queue_name, exchange_name, routing_key in CONSUMER_QUEUES:
        dead_queue_name = f"{queue_name}.dead"

        # Dead-letter queue — permanent; no TTL, no dead-letter routing
        dead_q = await channel.declare_queue(dead_queue_name, durable=True)
        await dead_q.bind(dead_ex, routing_key=dead_queue_name)

        # Retry queues (5s → 30s → 120s); each dead-letters back to main queue
        for attempt, ttl_ms in RETRY_DELAYS_MS.items():
            retry_name = f"{queue_name}.retry.{ttl_ms // 1000}s"
            await channel.declare_queue(
                retry_name,
                durable=True,
                arguments={
                    "x-message-ttl": ttl_ms,
                    # Dead-letter via default exchange, back to the main queue
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": queue_name,
                },
            )

        # Main consumer queue — dead-letters to permanent DLQ on hard failures
        main_q = await channel.declare_queue(
            queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": DEAD_EXCHANGE,
                "x-dead-letter-routing-key": dead_queue_name,
            },
        )
        ex = exchanges[exchange_name]
        await main_q.bind(ex, routing_key=routing_key)

        log.info("Declared queue %s bound to %s/%s", queue_name, exchange_name, routing_key)

    log.info("RabbitMQ topology declared successfully")
