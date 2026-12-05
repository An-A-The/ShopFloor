"""JWT encode/decode and FastAPI dependencies for FactoryPulse services."""
import os
import uuid
from datetime import datetime, timezone, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pydantic import ValidationError

from fp_auth.models import TokenData

_SECRET = os.environ.get("JWT_SECRET_KEY", "changeme-not-safe-for-production")
_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256")
_EXPIRE_MINUTES = int(os.environ.get("JWT_EXPIRE_MINUTES", "30"))

# tokenUrl is used for Swagger UI docs only; actual login is at /api/auth/login
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=_EXPIRE_MINUTES))
    payload.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    if "jti" not in payload:
        payload["jti"] = str(uuid.uuid4())
    return jwt.encode(payload, _SECRET, algorithm=_ALGORITHM)


def _decode_token(token: str) -> TokenData:
    try:
        payload = jwt.decode(token, _SECRET, algorithms=[_ALGORITHM])
        return TokenData(
            sub=payload["sub"],
            email=payload["email"],
            role=payload["role"],
            scopes=payload.get("scopes", []),
            jti=payload.get("jti", ""),
        )
    except (JWTError, KeyError, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    header_token: Annotated[str | None, Depends(oauth2_scheme)],
    query_token: str | None = Query(None, alias="access_token"),
) -> TokenData:
    token = header_token or query_token
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _decode_token(token)


def require_scope(*required_scopes: str):
    """Dependency factory. Usage: Depends(require_scope("production:read"))"""
    async def dep(
        header_token: Annotated[str | None, Depends(oauth2_scheme)],
        query_token: str | None = Query(None, alias="access_token"),
    ) -> TokenData:
        token = header_token or query_token
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token_data = _decode_token(token)
        missing = [s for s in required_scopes if s not in token_data.scopes]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scope(s): {', '.join(missing)}",
            )
        return token_data
    return dep
