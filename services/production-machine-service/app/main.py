import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.production import router as lines_router
from app.api.production import machines_router
from app.api.machine_events import router as events_router
from app.config import settings
from app.database import async_session_factory
from app.messaging.relay import run_relay

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    relay_task = asyncio.create_task(
        run_relay(async_session_factory, settings.rabbitmq_url),
        name="outbox-relay",
    )
    log.info("Outbox relay task started")
    try:
        yield
    finally:
        relay_task.cancel()
        try:
            await relay_task
        except asyncio.CancelledError:
            pass
        log.info("Outbox relay task stopped")


app = FastAPI(
    title="Production & Machine Event Service",
    description="Manages production lines, machines, machine state events, and downtime. Publishes transactional outbox events.",
    version="0.3.0",
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(lines_router)
app.include_router(machines_router)
app.include_router(events_router)
