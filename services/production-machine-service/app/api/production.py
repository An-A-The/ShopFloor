import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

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

router = APIRouter(prefix="/production-lines", tags=["Production Lines"])


@router.post(
    "",
    response_model=ProductionLineResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a production line",
)
async def create_production_line(
    body: ProductionLineCreate,
    db: AsyncSession = Depends(get_db),
) -> ProductionLineResponse:
    line = ProductionLine(**body.model_dump())
    db.add(line)
    await db.commit()
    await db.refresh(line)
    return ProductionLineResponse.model_validate(line)


@router.get(
    "",
    response_model=ProductionLineListResponse,
    summary="List production lines",
)
async def list_production_lines(
    plant_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> ProductionLineListResponse:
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

    return ProductionLineListResponse(
        items=[ProductionLineResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{line_id}",
    response_model=ProductionLineResponse,
    summary="Get a production line",
)
async def get_production_line(
    line_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> ProductionLineResponse:
    row = await db.get(ProductionLine, line_id)
    if not row:
        raise HTTPException(status_code=404, detail="Production line not found")
    return ProductionLineResponse.model_validate(row)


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
    db: AsyncSession = Depends(get_db),
) -> MachineResponse:
    line = await db.get(ProductionLine, body.line_id)
    if not line:
        raise HTTPException(status_code=404, detail="Production line not found")
    machine = Machine(**body.model_dump())
    db.add(machine)
    await db.commit()
    await db.refresh(machine)
    return MachineResponse.model_validate(machine)


@machines_router.get(
    "",
    response_model=MachineListResponse,
    summary="List machines",
)
async def list_machines(
    line_id: uuid.UUID | None = Query(None),
    plant_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> MachineListResponse:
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

    return MachineListResponse(
        items=[MachineResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@machines_router.get(
    "/{machine_id}",
    response_model=MachineResponse,
    summary="Get a machine",
)
async def get_machine(
    machine_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> MachineResponse:
    row = await db.get(Machine, machine_id)
    if not row:
        raise HTTPException(status_code=404, detail="Machine not found")
    return MachineResponse.model_validate(row)
