import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.health import router as health_router
from app.api.production import router as lines_router
from app.api.production import machines_router
from app.api.machine_events import router as events_router
from app.broadcast_hub import hub
from app.config import settings
from app.database import async_session_factory
from app.grpc_server import serve_grpc
from app.messaging.relay import run_relay
from fp_auth.errors import add_error_handlers
from fp_auth.middleware import configure_json_logging

configure_json_logging("production-machine-service", level=settings.log_level)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    relay_task = asyncio.create_task(
        run_relay(async_session_factory, settings.rabbitmq_url),
        name="outbox-relay",
    )
    grpc_server = await serve_grpc(hub, port=settings.grpc_port)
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
        await grpc_server.stop(grace=5)
        log.info("gRPC server stopped")


app = FastAPI(
    title="Production & Machine Event Service",
    description="Manages production lines, machines, machine state events, and downtime. Publishes transactional outbox events.",
    version="0.3.0",
    lifespan=lifespan,
)

add_error_handlers(app)
Instrumentator().instrument(app).expose(app, endpoint="/metrics")

app.include_router(health_router)
app.include_router(lines_router)
app.include_router(machines_router)
app.include_router(events_router)
