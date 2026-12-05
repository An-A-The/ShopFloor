"""pytest config for auth-service tests."""
import os
import pytest
from httpx import AsyncClient, ASGITransport

# Set env before importing app
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-tests-only")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("JWT_EXPIRE_MINUTES", "30")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://auth_user:auth_pass@localhost:5432/auth_db",
)

from app.main import app  # noqa: E402


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
