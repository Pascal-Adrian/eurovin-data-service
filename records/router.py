from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api_keys.dependencies import get_api_key_request
from api_keys.models import APIKeyRequest
from db import get_async_db
from records.models import Record, RecordKey, RecordServiceAction, ServiceAction
from records.schemas import (
    RecordCreate,
    RecordResponse,
    RecordSearch,
    ServiceActionPublicResponse,
)

RecordsRouter = APIRouter(
    prefix="/records",
    tags=["Records"],
    dependencies=[Depends(get_api_key_request)],
)


@RecordsRouter.get("/service-actions", response_model=list[ServiceActionPublicResponse])
async def list_service_actions(db: AsyncSession = Depends(get_async_db)):
    result = await db.execute(select(ServiceAction).order_by(ServiceAction.code))
    return result.scalars().all()


@RecordsRouter.post(
    "", response_model=RecordResponse, status_code=status.HTTP_201_CREATED
)
async def create_record(
    body: RecordCreate,
    token_request: APIKeyRequest = Depends(get_api_key_request),
    db: AsyncSession = Depends(get_async_db),
):
    found_actions: list[ServiceAction] = []
    if body.service_action_codes:
        actions_result = await db.execute(
            select(ServiceAction).where(
                ServiceAction.code.in_(body.service_action_codes)
            )
        )
        found_actions = list(actions_result.scalars().all())
        found_codes = {a.code for a in found_actions}
        missing = set(body.service_action_codes) - found_codes
        if missing:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown service action codes: {sorted(missing)}",
            )

    record = Record(date=body.date, vin=body.vin, mileage=body.mileage)
    db.add(record)
    await db.flush()

    db.add(RecordKey(record_id=record.id, key_request_id=token_request.id))
    for action in found_actions:
        db.add(RecordServiceAction(record_id=record.id, service_action_id=action.id))

    await db.commit()

    return RecordResponse(
        date=record.date,
        vin=record.vin,
        mileage=record.mileage,
        service_action_codes=sorted(a.code for a in found_actions),
    )


@RecordsRouter.post("/search", response_model=list[RecordResponse])
async def search_records_by_vin(
    body: RecordSearch,
    db: AsyncSession = Depends(get_async_db),
):
    records_result = await db.execute(
        select(Record).where(Record.vin == body.vin).order_by(Record.date.desc())
    )
    records = list(records_result.scalars().all())

    if not records:
        return []

    record_ids = [r.id for r in records]
    actions_result = await db.execute(
        select(RecordServiceAction.record_id, ServiceAction)
        .join(ServiceAction, ServiceAction.id == RecordServiceAction.service_action_id)
        .where(RecordServiceAction.record_id.in_(record_ids))
    )
    actions_by_record: dict[UUID, list[int]] = defaultdict(list)
    for record_id, action in actions_result.all():
        actions_by_record[record_id].append(action.code)

    return [
        RecordResponse(
            date=r.date,
            vin=r.vin,
            mileage=r.mileage,
            service_action_codes=sorted(actions_by_record[r.id]),
        )
        for r in records
    ]
