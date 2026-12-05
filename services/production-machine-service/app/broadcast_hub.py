"""In-memory pub/sub hub: broadcasts machine state changes to active gRPC stream subscribers."""
import asyncio
import logging
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class MachineStateUpdate:
    machine_id: str
    line_id: str
    plant_id: str
    new_state: str
    previous_state: str
    occurred_at: str


class BroadcastHub:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def publish(self, event: MachineStateUpdate) -> None:
        dead: set[asyncio.Queue] = set()
        for q in self._subscribers:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("Stream subscriber queue full — dropping event for machine %s", event.machine_id)
            except Exception:
                dead.add(q)
        self._subscribers -= dead

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


hub = BroadcastHub()
