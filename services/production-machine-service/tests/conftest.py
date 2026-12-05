import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from fp_auth.jwt import create_access_token

_VIEWER = ["production:read", "quality:read", "intelligence:read", "incidents:read", "alerts:read"]
_OPERATOR = _VIEWER + ["production:write", "quality:write", "incidents:write"]
_ADMIN = _OPERATOR + ["alerts:manage", "users:manage", "system:configure"]


@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac


@pytest.fixture
def viewer_headers() -> dict:
    token = create_access_token({"sub": "v-id", "email": "v@test.local", "role": "viewer", "scopes": _VIEWER})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def operator_headers() -> dict:
    token = create_access_token({"sub": "o-id", "email": "o@test.local", "role": "operator", "scopes": _OPERATOR})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers() -> dict:
    token = create_access_token({"sub": "a-id", "email": "a@test.local", "role": "admin", "scopes": _ADMIN})
    return {"Authorization": f"Bearer {token}"}
