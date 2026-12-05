import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.health import router as health_router
from app.api.alert_rules import router as alerts_router
from app.config import settings
from app.database import async_session_factory
from app.messaging.consumer import run_consumers
from fp_auth.errors import add_error_handlers
from fp_auth.middleware import configure_json_logging

configure_json_logging("alert-notification-service", level=settings.log_level)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    consumer_task = asyncio.create_task(
        run_consumers(async_session_factory, settings.rabbitmq_url),
        name="alert-consumers",
    )
    log.info("Alert consumer task started")
    try:
        yield
    finally:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
        log.info("Alert consumer task stopped")


app = FastAPI(
    title="Alert & Notification Service",
    description=(
        "Evaluates configurable alert rules against ShopFloor machine and quality events "
        "and delivers webhook notifications. Subscribe to sf.machine.events and sf.quality.events "
        "RabbitMQ exchanges. Manage rules via REST API."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

add_error_handlers(app)
Instrumentator().instrument(app).expose(app, endpoint="/metrics")

app.include_router(health_router)
app.include_router(alerts_router)
