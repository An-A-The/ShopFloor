import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.incidents import router as incidents_router
from app.config import settings
from app.database import async_session_factory
from app.messaging.consumer import run_consumers

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    consumer_task = asyncio.create_task(
        run_consumers(async_session_factory, settings.rabbitmq_url),
        name="incident-consumer",
    )
    log.info("Incident consumer task started")
    try:
        yield
    finally:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
        log.info("Incident consumer task stopped")


app = FastAPI(
    title="Incident & Corrective Action Service",
    description="Automatically raises incidents from machine downtime and quality nonconformance events.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(incidents_router)
