import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.health import router as health_router
from app.api.inspection import router as batches_router
from app.api.inspection import nc_router
from app.config import settings
from app.database import async_session_factory
from app.messaging.relay import run_relay
from fp_auth.errors import add_error_handlers
from fp_auth.middleware import configure_json_logging

configure_json_logging("quality-inspection-service", level=settings.log_level)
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
    title="Quality & Inspection Service",
    description="Manages inspection batches, inspection records, and nonconformance lifecycle. Publishes transactional outbox events.",
    version="0.3.0",
    lifespan=lifespan,
)

add_error_handlers(app)
Instrumentator().instrument(app).expose(app, endpoint="/metrics")

app.include_router(health_router)
app.include_router(batches_router)
app.include_router(nc_router)
