"""Shared JWT models for fp-auth."""
import uuid
from pydantic import BaseModel


class TokenData(BaseModel):
    sub: str
    email: str
    role: str
    scopes: list[str]
    jti: str
