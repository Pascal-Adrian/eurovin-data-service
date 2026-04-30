from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import require_admin
from auth.models import User
from db import get_async_db
from api_keys.models import APIKeyRequest, APIKeyStatus
from api_keys.schemas import AdminAPIKeyRequestResponse

AdminAPIKeysRouter = APIRouter(prefix="/keys", tags=["Admin - API Keys"])

_ReviewerUser = aliased(User)


def _build_response(
    key_req: APIKeyRequest, user_email: str, reviewed_by_email: str | None = None
) -> AdminAPIKeyRequestResponse:
    data = {
        field: getattr(key_req, field)
        for field in AdminAPIKeyRequestResponse.model_fields
        if hasattr(key_req, field)
    }
    data["user_email"] = user_email
    data["reviewed_by_email"] = reviewed_by_email
    return AdminAPIKeyRequestResponse.model_validate(data)


@AdminAPIKeysRouter.get("", response_model=list[AdminAPIKeyRequestResponse])
async def list_key_requests(
    key_status: APIKeyStatus | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_async_db),
):
    query = (
        select(APIKeyRequest, User.email, _ReviewerUser.email)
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
        _build_response(key_req, email, reviewer_email)
        for key_req, email, reviewer_email in result.all()
    ]


@AdminAPIKeysRouter.get("/{request_id}", response_model=AdminAPIKeyRequestResponse)
async def get_key_request(
    request_id: UUID,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest, User.email, _ReviewerUser.email)
        .join(User, APIKeyRequest.user_id == User.id)
        .outerjoin(_ReviewerUser, APIKeyRequest.reviewed_by == _ReviewerUser.id)
        .where(APIKeyRequest.id == request_id)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key request not found",
        )
    return _build_response(row[0], row[1], row[2])


@AdminAPIKeysRouter.post(
    "/{request_id}/approve", response_model=AdminAPIKeyRequestResponse
)
async def approve_key_request(
    request_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest, User.email)
        .join(User, APIKeyRequest.user_id == User.id)
        .where(APIKeyRequest.id == request_id)
        .with_for_update(of=APIKeyRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key request not found",
        )
    key_req, user_email = row
    if key_req.status != APIKeyStatus.pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Key request is already {key_req.status.value}",
        )

    key_req.status = APIKeyStatus.approved
    key_req.approved_at = datetime.now(timezone.utc)
    key_req.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(key_req)
    return _build_response(key_req, user_email, current_admin.email)


@AdminAPIKeysRouter.post(
    "/{request_id}/reject", response_model=AdminAPIKeyRequestResponse
)
async def reject_key_request(
    request_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest, User.email)
        .join(User, APIKeyRequest.user_id == User.id)
        .where(APIKeyRequest.id == request_id)
        .with_for_update(of=APIKeyRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key request not found",
        )
    key_req, user_email = row
    if key_req.status != APIKeyStatus.pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Key request is already {key_req.status.value}",
        )

    key_req.status = APIKeyStatus.rejected
    key_req.rejected_at = datetime.now(timezone.utc)
    key_req.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(key_req)
    return _build_response(key_req, user_email, current_admin.email)


@AdminAPIKeysRouter.post(
    "/{request_id}/revoke", response_model=AdminAPIKeyRequestResponse
)
async def revoke_key_request(
    request_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest, User.email)
        .join(User, APIKeyRequest.user_id == User.id)
        .where(APIKeyRequest.id == request_id)
        .with_for_update(of=APIKeyRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key request not found",
        )
    key_req, user_email = row
    if key_req.status != APIKeyStatus.approved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only approved keys can be revoked",
        )

    key_req.status = APIKeyStatus.revoked
    key_req.key_hash = None
    key_req.revoked_at = datetime.now(timezone.utc)
    key_req.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(key_req)
    return _build_response(key_req, user_email, current_admin.email)
