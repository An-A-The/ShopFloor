import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import cache_del, cache_get, cache_set
from app.database import get_db
from app.models.production import Machine, ProductionLine
from app.schemas import (
    MachineCreate,
    MachineListResponse,
    MachineResponse,
    ProductionLineCreate,
    ProductionLineListResponse,
    ProductionLineResponse,
)
from fp_auth.jwt import require_scope

router = APIRouter(prefix="/production-lines", tags=["Production Lines"])

_read = Depends(require_scope("production:read"))
_write = Depends(require_scope("production:write"))


@router.post(
    "",
    response_model=ProductionLineResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a production line",
)
async def create_production_line(
    body: ProductionLineCreate,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> ProductionLineResponse:
    line = ProductionLine(**body.model_dump())
    db.add(line)
    await db.commit()
    await db.refresh(line)
    await cache_del(
        "production:lines:all:p1:ps20",
        f"production:lines:{line.plant_id}:p1:ps20",
    )
    return ProductionLineResponse.model_validate(line)


@router.get(
    "",
    summary="List production lines",
)
async def list_production_lines(
    plant_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    cache_key = f"production:lines:{plant_id or 'all'}:p{page}:ps{page_size}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    base_q = select(ProductionLine)
    count_q = select(func.count()).select_from(ProductionLine)
    if plant_id:
        base_q = base_q.where(ProductionLine.plant_id == plant_id)
        count_q = count_q.where(ProductionLine.plant_id == plant_id)

    total = (await db.execute(count_q)).scalar_one()
    rows = (
        await db.execute(
            base_q.order_by(ProductionLine.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    result = ProductionLineListResponse(
        items=[ProductionLineResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    payload = result.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=60)
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})


@router.get(
    "/{line_id}",
    summary="Get a production line",
)
async def get_production_line(
    line_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    cache_key = f"production:line:{line_id}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    row = await db.get(ProductionLine, line_id)
    if not row:
        raise HTTPException(status_code=404, detail="Production line not found")
    result = ProductionLineResponse.model_validate(row)
    payload = result.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=120)
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})


# ── Machines nested under lines ───────────────────────────────────────────────

machines_router = APIRouter(prefix="/machines", tags=["Machines"])


@machines_router.post(
    "",
    response_model=MachineResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a machine",
)
async def create_machine(
    body: MachineCreate,
    _: object = _write,
    db: AsyncSession = Depends(get_db),
) -> MachineResponse:
    line = await db.get(ProductionLine, body.line_id)
    if not line:
        raise HTTPException(status_code=404, detail="Production line not found")
    machine = Machine(**body.model_dump())
    db.add(machine)
    await db.commit()
    await db.refresh(machine)
    await cache_del(
        "production:machines:all:p1:ps20",
        f"production:machines:{machine.line_id}:p1:ps20",
        f"production:machines:{machine.plant_id}:p1:ps20",
    )
    return MachineResponse.model_validate(machine)


@machines_router.get(
    "",
    summary="List machines",
)
async def list_machines(
    line_id: uuid.UUID | None = Query(None),
    plant_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    filter_key = f"{line_id or 'all'}"
    if plant_id:
        filter_key = f"{plant_id}"
    cache_key = f"production:machines:{filter_key}:p{page}:ps{page_size}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    base_q = select(Machine)
    count_q = select(func.count()).select_from(Machine)
    if line_id:
        base_q = base_q.where(Machine.line_id == line_id)
        count_q = count_q.where(Machine.line_id == line_id)
    if plant_id:
        base_q = base_q.where(Machine.plant_id == plant_id)
        count_q = count_q.where(Machine.plant_id == plant_id)

    total = (await db.execute(count_q)).scalar_one()
    rows = (
        await db.execute(
            base_q.order_by(Machine.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    result = MachineListResponse(
        items=[MachineResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    payload = result.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=60)
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})


@machines_router.get(
    "/{machine_id}",
    summary="Get a machine",
)
async def get_machine(
    machine_id: uuid.UUID,
    _: object = _read,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    cache_key = f"production:machine:{machine_id}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return JSONResponse(content=cached, headers={"X-Cache": "HIT"})

    row = await db.get(Machine, machine_id)
    if not row:
        raise HTTPException(status_code=404, detail="Machine not found")
    result = MachineResponse.model_validate(row)
    payload = result.model_dump(mode="json")
    await cache_set(cache_key, payload, ttl=120)
    return JSONResponse(content=payload, headers={"X-Cache": "MISS"})
