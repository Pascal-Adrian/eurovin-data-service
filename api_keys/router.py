import hashlib
import secrets
from datetime import datetime, timedelta, timezone, time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import require_approved_user, require_verified_user
from auth.models import User
from db import get_async_db
from dependencies.rate_limiter import RateLimiter
from settings import get_settings
from api_keys.models import APIKeyRequest, APIKeyStatus
from api_keys.schemas import APIKeyCreate, APIKeyResponse, APIKeyCreateResponse

_settings = get_settings()


def _make_limiter(setting_value: str, name: str) -> RateLimiter:
    limit, window = setting_value.split(":")
    return RateLimiter(limit=int(limit), window=float(window), name=name)


APIKeysRouter = APIRouter(prefix="/keys", tags=["API Keys"])

_create_limiter = _make_limiter(_settings.api_key_request_rate_limit, "api_key_create")


@APIKeysRouter.post(
    "",
    response_model=APIKeyCreateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_create_limiter)],
)
async def create_key(
    body: APIKeyCreate,
    current_user: User = Depends(require_approved_user),
    db: AsyncSession = Depends(get_async_db),
):
    existing = await db.execute(
        select(APIKeyRequest).where(
            APIKeyRequest.user_id == current_user.id,
            APIKeyRequest.status == APIKeyStatus.active,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active key. Cancel it before creating a new one.",
        )

    now = datetime.now(timezone.utc)
    raw_key = f"evk_{secrets.token_urlsafe(32)}"
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()

    if body.expire_date is not None:
        expires_at = datetime.combine(
            body.expire_date, time.min, tzinfo=timezone.utc
        ) + timedelta(days=1)
    else:
        expires_at = now + timedelta(days=_settings.api_key_expire_days)

    key_record = APIKeyRequest(
        user_id=current_user.id,
        key_hash=key_hash,
        requested_expire_date=body.expire_date,
        expires_at=expires_at,
    )
    db.add(key_record)
    await db.commit()
    await db.refresh(key_record)

    response_data = APIKeyResponse.model_validate(key_record).model_dump()
    return APIKeyCreateResponse(**response_data, key=raw_key)


@APIKeysRouter.get("", response_model=list[APIKeyResponse])
async def list_my_keys(
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest)
        .where(APIKeyRequest.user_id == current_user.id)
        .order_by(APIKeyRequest.created_at.desc())
    )
    return result.scalars().all()


@APIKeysRouter.post("/{key_id}/cancel", response_model=APIKeyResponse)
async def cancel_key(
    key_id: UUID,
    current_user: User = Depends(require_verified_user),
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(APIKeyRequest)
        .where(
            APIKeyRequest.id == key_id,
            APIKeyRequest.user_id == current_user.id,
        )
        .with_for_update()
    )
    key_record = result.scalar_one_or_none()

    if key_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Key not found",
        )
    if key_record.status != APIKeyStatus.active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Key cannot be cancelled (status: {key_record.status.value})",
        )

    key_record.status = APIKeyStatus.cancelled
    key_record.key_hash = None
    key_record.cancelled_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(key_record)
    return key_record
