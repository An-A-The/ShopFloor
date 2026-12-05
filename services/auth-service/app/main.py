"""Auth service entry point."""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import select

from app.api.health import router as health_router
from app.api.auth import router as auth_router, hash_password
from app.api.users import router as users_router
from app.config import settings
from app.database import async_session_factory
from app.models.user import User
from fp_auth.errors import add_error_handlers
from fp_auth.middleware import configure_json_logging

configure_json_logging("auth-service", level=settings.log_level)
log = logging.getLogger(__name__)


async def _bootstrap_admin() -> None:
    email = settings.admin_email.strip()
    password = settings.admin_initial_password.strip()
    if not email or not password:
        return
    async with async_session_factory() as session:
        existing = (
            await session.execute(select(User).where(User.role == "admin"))
        ).scalar_one_or_none()
        if existing:
            return
        admin = User(
            email=email,
            hashed_password=hash_password(password),
            role="admin",
        )
        session.add(admin)
        await session.commit()
        log.info("Bootstrap admin created: %s", email)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await _bootstrap_admin()
    yield


app = FastAPI(
    title="Auth Service",
    description="JWT authentication, user management and role-based access for FactoryPulse.",
    version="1.0.0",
    lifespan=lifespan,
)

add_error_handlers(app)
Instrumentator().instrument(app).expose(app, endpoint="/metrics")

app.include_router(health_router)
app.include_router(auth_router, prefix="", tags=["Auth"])
app.include_router(users_router)
