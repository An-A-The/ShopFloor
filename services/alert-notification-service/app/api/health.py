from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database import async_session_factory

router = APIRouter()


@router.get("/health")
async def liveness():
    return {"status": "alive", "service": "alert-notification-service"}


@router.get("/ready")
async def readiness():
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected"}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "database_unreachable"},
        )
