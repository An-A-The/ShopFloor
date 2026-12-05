import uuid
from sqlalchemy import Boolean, String, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from app.database import Base

VALID_ROLES = {"viewer", "operator", "admin"}

ROLE_SCOPES: dict[str, list[str]] = {
    "viewer": [
        "production:read",
        "quality:read",
        "intelligence:read",
        "incidents:read",
        "alerts:read",
    ],
    "operator": [
        "production:read",
        "production:write",
        "quality:read",
        "quality:write",
        "intelligence:read",
        "incidents:read",
        "incidents:write",
        "alerts:read",
    ],
    "admin": [
        "production:read",
        "production:write",
        "quality:read",
        "quality:write",
        "intelligence:read",
        "incidents:read",
        "incidents:write",
        "alerts:read",
        "alerts:manage",
        "users:manage",
        "system:configure",
    ],
}


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
