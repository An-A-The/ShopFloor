"""Redis Pub/Sub for distributing machine state events across service replicas.

Events published from any replica of production-machine-service are broadcast
to all subscribers on the Redis channel, enabling SSE clients connected to
different replicas to receive the full event stream.

Limitation: SSE requires Redis to be available. If Redis is unavailable,
subscribe_machine_events() yields nothing and SSE streams end cleanly after
the initial 'connected' message. NGINX IP-level rate limiting and the
in-process BroadcastHub (used by gRPC streaming) are unaffected.
"""

import asyncio
import json
import logging

from app.broadcast_hub import MachineStateUpdate
from app.cache import get_redis

log = logging.getLogger(__name__)

CHANNEL = "sf.machine.state"


async def publish_machine_event(event: MachineStateUpdate) -> None:
    """Publish a machine state update to Redis Pub/Sub (best-effort, fire-and-forget)."""
    r = get_redis()
    if r is None:
        return
    try:
        payload = json.dumps({
            "machine_id": event.machine_id,
            "line_id": event.line_id,
            "plant_id": event.plant_id,
            "new_state": event.new_state,
            "previous_state": event.previous_state,
            "occurred_at": event.occurred_at,
        })
        await r.publish(CHANNEL, payload)
    except Exception as exc:
        log.warning("Failed to publish machine event to Redis Pub/Sub: %s", exc)


async def subscribe_machine_events():
    """Async generator — yields raw event dicts from Redis Pub/Sub.

    Polls with a 1 s check interval so heartbeats can be sent every ~25 s.
    Yields None on each idle tick (caller decides whether to send a heartbeat).
    Returns immediately if Redis is unavailable.
    """
    r = get_redis()
    if r is None:
        log.warning("Redis unavailable — SSE machine events stream disabled")
        return
    pubsub = r.pubsub()
    try:
        await pubsub.subscribe(CHANNEL)
        while True:
            message = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=1.0
            )
            if message is not None and message.get("type") == "message":
                try:
                    yield json.loads(message["data"])
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue
            else:
                yield None  # idle tick — caller may send heartbeat
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.warning("Redis Pub/Sub error in machine event stream: %s", exc)
    finally:
        try:
            await pubsub.unsubscribe(CHANNEL)
        except Exception:
            pass
