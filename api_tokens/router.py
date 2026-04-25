import hashlib
import secrets
from datetime import datetime, timedelta, timezone, time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import require_verified_user
from auth.models import User
from db import get_async_db
from dependencies.rate_limiter import RateLimiter
from settings import get_settings
from api_tokens.models import APITokenRequest, TokenStatus
from api_tokens.schemas import (
    TokenRequestCreate,
    TokenRequestResponse,
    TokenRetrieveResponse,
)

_settings = get_settings()


def _make_limiter(setting_value: str, name: str) -> RateLimiter:
    limit, window = setting_value.split(":")
    return RateLimiter(limit=int(limit), window=float(window), name=name)


APITokenRouter = APIRouter(prefix="/tokens", tags=["Tokens"])

_request_limiter = _make_limiter(
    _settings.api_token_request_rate_limit, "api_token_request"
)
_retrieve_limiter = _make_limiter(
    _settings.api_token_retrieve_rate_limit, "api_token_retrieve"
)


@APITokenRouter.post(
    "/request",
    response_model=TokenRequestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_request_limiter)],
)
async def request_token(
    body: TokenRequestCreate,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    token_request = APITokenRequest(
        user_id=current_user.id,
        description=body.description,
        requested_expire_date=body.expire_date,
    )
    db.add(token_request)
    await db.commit()
    await db.refresh(token_request)
    return token_request


@APITokenRouter.get("", response_model=list[TokenRequestResponse])
async def list_my_requests(
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest)
        .where(APITokenRequest.user_id == current_user.id)
        .order_by(APITokenRequest.created_at.desc())
    )
    return result.scalars().all()


@APITokenRouter.post(
    "/{request_id}/retrieve",
    response_model=TokenRetrieveResponse,
    dependencies=[Depends(_retrieve_limiter)],
)
async def retrieve_token(
    request_id: UUID,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest)
        .where(
            APITokenRequest.id == request_id,
            APITokenRequest.user_id == current_user.id,
        )
        .with_for_update()
    )
    token_request = result.scalar_one_or_none()

    if token_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token request not found",
        )
    if token_request.status != TokenStatus.approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token request is not approved",
        )
    if token_request.retrieved_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token has already been retrieved",
        )

    now = datetime.now(timezone.utc)
    token = f"evt_{secrets.token_urlsafe(32)}"
    token_request.token_hash = hashlib.sha256(token.encode()).hexdigest()
    token_request.retrieved_at = now
    if token_request.requested_expire_date is not None:
        token_request.expires_at = datetime.combine(
            token_request.requested_expire_date, time.min, tzinfo=timezone.utc
        ) + timedelta(days=1)
    else:
        token_request.expires_at = now + timedelta(days=_settings.api_token_expire_days)
    await db.commit()

    return TokenRetrieveResponse(token=token)


@APITokenRouter.post("/{request_id}/cancel", response_model=TokenRequestResponse)
async def cancel_token_request(
    request_id: UUID,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APITokenRequest)
        .where(
            APITokenRequest.id == request_id,
            APITokenRequest.user_id == current_user.id,
        )
        .with_for_update()
    )
    token_request = result.scalar_one_or_none()

    if token_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token request not found",
        )
    if token_request.status not in (TokenStatus.pending, TokenStatus.approved):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Token request cannot be cancelled (status: {token_request.status.value})",
        )

    token_request.status = TokenStatus.cancelled
    token_request.token_hash = None
    token_request.cancelled_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(token_request)
    return token_request
