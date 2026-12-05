"""RabbitMQ topology for S5 alert-notification-service.

Binds two queues to the existing ShopFloor exchanges:
  sf.alerts.machine  ← sf.machine.events  (machine.#)
  sf.alerts.quality  ← sf.quality.events  (quality.#)
"""
import logging

import aio_pika

log = logging.getLogger(__name__)

MACHINE_EXCHANGE = "sf.machine.events"
QUALITY_EXCHANGE = "sf.quality.events"
DEAD_EXCHANGE = "sf.dead.letter"

ALERT_QUEUES = [
    ("sf.alerts.machine", MACHINE_EXCHANGE, "machine.#"),
    ("sf.alerts.quality", QUALITY_EXCHANGE, "quality.#"),
]

RETRY_DELAYS_MS = {1: 5_000, 2: 30_000, 3: 120_000}


async def declare_topology(channel: aio_pika.abc.AbstractChannel) -> None:
    machine_ex = await channel.declare_exchange(
        MACHINE_EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
    )
    quality_ex = await channel.declare_exchange(
        QUALITY_EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
    )
    dead_ex = await channel.declare_exchange(
        DEAD_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True
    )
    exchanges = {MACHINE_EXCHANGE: machine_ex, QUALITY_EXCHANGE: quality_ex}

    for queue_name, exchange_name, routing_key in ALERT_QUEUES:
        dead_q = await channel.declare_queue(f"{queue_name}.dead", durable=True)
        await dead_q.bind(dead_ex, routing_key=f"{queue_name}.dead")

        for _, ttl_ms in RETRY_DELAYS_MS.items():
            retry_name = f"{queue_name}.retry.{ttl_ms // 1000}s"
            await channel.declare_queue(
                retry_name,
                durable=True,
                arguments={
                    "x-message-ttl": ttl_ms,
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": queue_name,
                },
            )

        main_q = await channel.declare_queue(
            queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": DEAD_EXCHANGE,
                "x-dead-letter-routing-key": f"{queue_name}.dead",
            },
        )
        await main_q.bind(exchanges[exchange_name], routing_key=routing_key)

    log.info("S5 alert topology declared")
