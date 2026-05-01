from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import require_admin
from auth.models import User
from auth.schemas import UserResponse
from db import get_async_db
from api_keys.models import APIKeyRequest, APIKeyStatus
from api_keys.schemas import AdminAPIKeyResponse

AdminAPIKeysRouter = APIRouter(prefix="/keys", tags=["Admin - API Keys"])

_ReviewerUser = aliased(User)


def _build_response(
    key_record: APIKeyRequest, user: User, reviewer: User | None = None
) -> AdminAPIKeyResponse:
    data = {
        field: getattr(key_record, field)
        for field in AdminAPIKeyResponse.model_fields
        if hasattr(key_record, field)
    }
    data["user"] = UserResponse.model_validate(user)
    data["reviewer"] = UserResponse.model_validate(reviewer) if reviewer else None
    return AdminAPIKeyResponse.model_validate(data)


@AdminAPIKeysRouter.get("", response_model=list[AdminAPIKeyResponse])
async def list_keys(
    key_status: APIKeyStatus | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_async_db),
):
    query = (
        select(APIKeyRequest, User, _ReviewerUser)
        .join(User, APIKeyRequest.user_id == User.id)
        .outerjoin(_ReviewerUser, APIKeyRequest.reviewed_by == _ReviewerUser.id)
        .order_by(APIKeyRequest.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    if key_status is not None:
        query = query.where(APIKeyRequest.status == key_status)

    result = await db.execute(query)
    return [
        _build_response(key_record, user, reviewer)
        for key_record, user, reviewer in result.all()
    ]


@AdminAPIKeysRouter.get("/{key_id}", response_model=AdminAPIKeyResponse)
async def get_key(
    key_id: UUID,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest, User, _ReviewerUser)
        .join(User, APIKeyRequest.user_id == User.id)
        .outerjoin(_ReviewerUser, APIKeyRequest.reviewed_by == _ReviewerUser.id)
        .where(APIKeyRequest.id == key_id)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key not found",
        )
    return _build_response(row[0], row[1], row[2])


@AdminAPIKeysRouter.post("/{key_id}/revoke", response_model=AdminAPIKeyResponse)
async def revoke_key(
    key_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest, User)
        .join(User, APIKeyRequest.user_id == User.id)
        .where(APIKeyRequest.id == key_id)
        .with_for_update(of=APIKeyRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key not found",
        )
    key_record, user = row
    if key_record.status != APIKeyStatus.active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active keys can be revoked",
        )

    key_record.status = APIKeyStatus.revoked
    key_record.key_hash = None
    key_record.revoked_at = datetime.now(timezone.utc)
    key_record.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(key_record)
    return _build_response(key_record, user, current_admin)