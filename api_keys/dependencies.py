import hashlib
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.models import User
from db import get_async_db
from api_keys.models import APIKeyRequest, APIKeyStatus

_bearer = HTTPBearer()


def _hash_credentials(credentials: HTTPAuthorizationCredentials) -> str:
    return hashlib.sha256(credentials.credentials.encode()).hexdigest()


async def get_api_key_request(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: AsyncSession = Depends(get_async_db),
) -> APIKeyRequest:
    key_hash = _hash_credentials(credentials)
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(APIKeyRequest)
        .join(User, User.id == APIKeyRequest.user_id)
        .where(
            APIKeyRequest.key_hash == key_hash,
            APIKeyRequest.status == APIKeyStatus.approved,
            APIKeyRequest.retrieved_at.is_not(None),
            (APIKeyRequest.expires_at.is_(None)) | (APIKeyRequest.expires_at > now),
            User.deleted_at.is_(None),
            User.email_verified_at.is_not(None),
        )
    )
    key_request = result.scalar_one_or_none()
    if key_request is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return key_request


async def get_api_key_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: AsyncSession = Depends(get_async_db),
) -> User:
    key_hash = _hash_credentials(credentials)
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(User)
        .join(APIKeyRequest, APIKeyRequest.user_id == User.id)
        .where(
            APIKeyRequest.key_hash == key_hash,
            APIKeyRequest.status == APIKeyStatus.approved,
            APIKeyRequest.retrieved_at.is_not(None),
            (APIKeyRequest.expires_at.is_(None)) | (APIKeyRequest.expires_at > now),
            User.deleted_at.is_(None),
            User.email_verified_at.is_not(None),
        )
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
