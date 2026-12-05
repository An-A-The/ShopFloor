import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.health import router as health_router
from app.api.analytics import router as analytics_router
from app.config import settings
from app.database import async_session_factory
from app.messaging.consumer import run_consumers
from fp_auth.errors import add_error_handlers
from fp_auth.middleware import configure_json_logging

configure_json_logging("operations-intelligence-service", level=settings.log_level)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    consumer_task = asyncio.create_task(
        run_consumers(async_session_factory, settings.rabbitmq_url),
        name="analytics-consumer",
    )
    log.info("Analytics consumer task started")
    try:
        yield
    finally:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
        log.info("Analytics consumer task stopped")


app = FastAPI(
    title="Operations Intelligence Service",
    description="Consumes production events, computes OEE, and exposes analytics APIs.",
    version="1.0.0",
    lifespan=lifespan,
)

add_error_handlers(app)
Instrumentator().instrument(app).expose(app, endpoint="/metrics")

app.include_router(health_router)
app.include_router(analytics_router)
