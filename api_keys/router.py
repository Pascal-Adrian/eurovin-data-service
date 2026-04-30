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
from api_keys.models import APIKeyRequest, APIKeyStatus
from api_keys.schemas import (
    APIKeyRequestCreate,
    APIKeyRequestResponse,
    APIKeyRetrieveResponse,
)

_settings = get_settings()


def _make_limiter(setting_value: str, name: str) -> RateLimiter:
    limit, window = setting_value.split(":")
    return RateLimiter(limit=int(limit), window=float(window), name=name)


APIKeysRouter = APIRouter(prefix="/keys", tags=["API Keys"])

_request_limiter = _make_limiter(
    _settings.api_key_request_rate_limit, "api_key_request"
)
_retrieve_limiter = _make_limiter(
    _settings.api_key_retrieve_rate_limit, "api_key_retrieve"
)


@APIKeysRouter.post(
    "/request",
    response_model=APIKeyRequestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_request_limiter)],
)
async def request_key(
    body: APIKeyRequestCreate,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    key_request = APIKeyRequest(
        user_id=current_user.id,
        description=body.description,
        requested_expire_date=body.expire_date,
    )
    db.add(key_request)
    await db.commit()
    await db.refresh(key_request)
    return key_request


@APIKeysRouter.get("", response_model=list[APIKeyRequestResponse])
async def list_my_requests(
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest)
        .where(APIKeyRequest.user_id == current_user.id)
        .order_by(APIKeyRequest.created_at.desc())
    )
    return result.scalars().all()


@APIKeysRouter.post(
    "/{request_id}/retrieve",
    response_model=APIKeyRetrieveResponse,
    dependencies=[Depends(_retrieve_limiter)],
)
async def retrieve_key(
    request_id: UUID,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest)
        .where(
            APIKeyRequest.id == request_id,
            APIKeyRequest.user_id == current_user.id,
        )
        .with_for_update()
    )
    key_request = result.scalar_one_or_none()

    if key_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key request not found",
        )
    if key_request.status != APIKeyStatus.approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Key request is not approved",
        )
    if key_request.retrieved_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Key has already been retrieved",
        )

    now = datetime.now(timezone.utc)
    key = f"evt_{secrets.token_urlsafe(32)}"
    key_request.key_hash = hashlib.sha256(key.encode()).hexdigest()
    key_request.retrieved_at = now
    if key_request.requested_expire_date is not None:
        key_request.expires_at = datetime.combine(
            key_request.requested_expire_date, time.min, tzinfo=timezone.utc
        ) + timedelta(days=1)
    else:
        key_request.expires_at = now + timedelta(days=_settings.api_key_expire_days)
    await db.commit()

    return APIKeyRetrieveResponse(key=key)


@APIKeysRouter.post("/{request_id}/cancel", response_model=APIKeyRequestResponse)
async def cancel_key_request(
    request_id: UUID,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest)
        .where(
            APIKeyRequest.id == request_id,
            APIKeyRequest.user_id == current_user.id,
        )
        .with_for_update()
    )
    key_request = result.scalar_one_or_none()

    if key_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key request not found",
        )
    if key_request.status not in (APIKeyStatus.pending, APIKeyStatus.approved):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Key request cannot be cancelled (status: {key_request.status.value})",
        )

    key_request.status = APIKeyStatus.cancelled
    key_request.key_hash = None
    key_request.cancelled_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(key_request)
    return key_request
