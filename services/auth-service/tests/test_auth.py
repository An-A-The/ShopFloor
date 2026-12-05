"""Auth endpoint tests for auth-service."""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient
from passlib.context import CryptContext

from app.database import get_db
from app.main import app
from app.models.user import User
from fp_auth.jwt import create_access_token

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

TEST_USER_ID = str(uuid.uuid4())
TEST_EMAIL = "admin@test.local"
TEST_PASSWORD = "testpassword"
TEST_HASH = pwd_context.hash(TEST_PASSWORD)


def _mock_user(active: bool = True) -> MagicMock:
    u = MagicMock(spec=User)
    u.id = uuid.UUID(TEST_USER_ID)
    u.email = TEST_EMAIL
    u.hashed_password = TEST_HASH
    u.role = "admin"
    u.is_active = active
    return u


def _mock_session_with_user(user) -> AsyncMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = user
    session = AsyncMock()
    session.execute = AsyncMock(return_value=result)
    session.get = AsyncMock(return_value=user)
    return session


def _override(session):
    async def _db():
        yield session
    return _db


def _valid_token() -> str:
    return create_access_token({
        "sub": TEST_USER_ID,
        "email": TEST_EMAIL,
        "role": "admin",
        "scopes": ["users:manage"],
    })


async def test_login_bad_credentials(client: AsyncClient):
    session = _mock_session_with_user(None)
    app.dependency_overrides[get_db] = _override(session)
    try:
        resp = await client.post("/login", json={"email": TEST_EMAIL, "password": "wrong"})
        assert resp.status_code == 401
        body = resp.json()
        assert "error" in body
        assert body["error"]["status"] == 401
        assert body["error"]["code"] == "UNAUTHORIZED"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_login_inactive_user(client: AsyncClient):
    session = _mock_session_with_user(_mock_user(active=False))
    app.dependency_overrides[get_db] = _override(session)
    try:
        resp = await client.post("/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_login_success(client: AsyncClient):
    session = _mock_session_with_user(_mock_user())
    app.dependency_overrides[get_db] = _override(session)
    try:
        resp = await client.post("/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
        assert resp.status_code == 200
        body = resp.json()
        assert "access_token" in body
        assert body["token_type"] == "bearer"
        assert body["expires_in"] > 0
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_me_no_token(client: AsyncClient):
    resp = await client.get("/me")
    assert resp.status_code == 401
    body = resp.json()
    assert "error" in body
    assert body["error"]["status"] == 401


async def test_me_invalid_token(client: AsyncClient):
    resp = await client.get("/me", headers={"Authorization": "Bearer garbage.token.here"})
    assert resp.status_code == 401


async def test_me_valid_token(client: AsyncClient):
    token = _valid_token()
    session = _mock_session_with_user(_mock_user())
    app.dependency_overrides[get_db] = _override(session)
    try:
        resp = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["email"] == TEST_EMAIL
        assert body["role"] == "admin"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_logout_success(client: AsyncClient):
    token = _valid_token()
    resp = await client.post("/logout", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 204
