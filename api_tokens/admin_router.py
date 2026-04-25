from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import require_admin
from auth.models import User
from db import get_async_db
from api_tokens.models import APITokenRequest, TokenStatus
from api_tokens.schemas import AdminTokenRequestResponse

AdminAPITokenRouter = APIRouter(prefix="/tokens", tags=["Admin - Tokens"])

_ReviewerUser = aliased(User)


def _build_response(
    token_req: APITokenRequest, user_email: str, reviewed_by_email: str | None = None
) -> AdminTokenRequestResponse:
    data = {
        field: getattr(token_req, field)
        for field in AdminTokenRequestResponse.model_fields
        if hasattr(token_req, field)
    }
    data["user_email"] = user_email
    data["reviewed_by_email"] = reviewed_by_email
    return AdminTokenRequestResponse.model_validate(data)


@AdminAPITokenRouter.get("", response_model=list[AdminTokenRequestResponse])
async def list_token_requests(
    token_status: TokenStatus | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_async_db),
):
    query = (
        select(APITokenRequest, User.email, _ReviewerUser.email)
        .join(User, APITokenRequest.user_id == User.id)
        .outerjoin(_ReviewerUser, APITokenRequest.reviewed_by == _ReviewerUser.id)
        .order_by(APITokenRequest.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    if token_status is not None:
        query = query.where(APITokenRequest.status == token_status)

    result = await db.execute(query)
    return [
        _build_response(req, email, reviewer_email)
        for req, email, reviewer_email in result.all()
    ]


@AdminAPITokenRouter.get("/{request_id}", response_model=AdminTokenRequestResponse)
async def get_token_request(
    request_id: UUID,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest, User.email, _ReviewerUser.email)
        .join(User, APITokenRequest.user_id == User.id)
        .outerjoin(_ReviewerUser, APITokenRequest.reviewed_by == _ReviewerUser.id)
        .where(APITokenRequest.id == request_id)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token request not found",
        )
    return _build_response(row[0], row[1], row[2])


@AdminAPITokenRouter.post(
    "/{request_id}/approve", response_model=AdminTokenRequestResponse
)
async def approve_token_request(
    request_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest, User.email)
        .join(User, APITokenRequest.user_id == User.id)
        .where(APITokenRequest.id == request_id)
        .with_for_update(of=APITokenRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token request not found",
        )
    token_req, user_email = row
    if token_req.status != TokenStatus.pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Token request is already {token_req.status.value}",
        )

    token_req.status = TokenStatus.approved
    token_req.approved_at = datetime.now(timezone.utc)
    token_req.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(token_req)
    return _build_response(token_req, user_email, current_admin.email)


@AdminAPITokenRouter.post(
    "/{request_id}/reject", response_model=AdminTokenRequestResponse
)
async def reject_token_request(
    request_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest, User.email)
        .join(User, APITokenRequest.user_id == User.id)
        .where(APITokenRequest.id == request_id)
        .with_for_update(of=APITokenRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token request not found",
        )
    token_req, user_email = row
    if token_req.status != TokenStatus.pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Token request is already {token_req.status.value}",
        )

    token_req.status = TokenStatus.rejected
    token_req.rejected_at = datetime.now(timezone.utc)
    token_req.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(token_req)
    return _build_response(token_req, user_email, current_admin.email)


@AdminAPITokenRouter.post(
    "/{request_id}/revoke", response_model=AdminTokenRequestResponse
)
async def revoke_token_request(
    request_id: UUID,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest, User.email)
        .join(User, APITokenRequest.user_id == User.id)
        .where(APITokenRequest.id == request_id)
        .with_for_update(of=APITokenRequest)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token request not found",
        )
    token_req, user_email = row
    if token_req.status != TokenStatus.approved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only approved tokens can be revoked",
        )

    token_req.status = TokenStatus.revoked
    token_req.token_hash = None
    token_req.revoked_at = datetime.now(timezone.utc)
    token_req.reviewed_by = current_admin.id
    await db.commit()
    await db.refresh(token_req)
    return _build_response(token_req, user_email, current_admin.email)
