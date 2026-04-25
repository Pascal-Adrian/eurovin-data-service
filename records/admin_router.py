from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_async_db
from records.models import ServiceAction
from records.schemas import ServiceActionAdminResponse, ServiceActionCreate

AdminRecordsRouter = APIRouter(prefix="/records", tags=["Admin - Records"])


@AdminRecordsRouter.get(
    "/service-actions", response_model=list[ServiceActionAdminResponse]
)
async def list_service_actions(db: AsyncSession = Depends(get_async_db)):
    result = await db.execute(select(ServiceAction).order_by(ServiceAction.code))
    return result.scalars().all()


@AdminRecordsRouter.post(
    "/service-actions",
    response_model=ServiceActionAdminResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_service_action(
    body: ServiceActionCreate,
    db: AsyncSession = Depends(get_async_db),
):
    existing = await db.execute(
        select(ServiceAction).where(ServiceAction.code == body.code)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Service action with code {body.code} already exists",
        )
    action = ServiceAction(code=body.code, name=body.name)
    db.add(action)
    await db.commit()
    await db.refresh(action)
    return action


@AdminRecordsRouter.delete(
    "/service-actions/{action_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_service_action(
    action_id: UUID,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(ServiceAction).where(ServiceAction.id == action_id)
    )
    action = result.scalar_one_or_none()
    if action is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service action not found",
        )
    await db.delete(action)
    await db.commit()