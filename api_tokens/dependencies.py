import hashlib
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.models import User
from db import get_async_db
from api_tokens.models import APITokenRequest, TokenStatus

_bearer = HTTPBearer()


def _hash_credentials(credentials: HTTPAuthorizationCredentials) -> str:
    return hashlib.sha256(credentials.credentials.encode()).hexdigest()


async def get_api_key_token_request(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: AsyncSession = Depends(get_async_db),
) -> APITokenRequest:
    token_hash = _hash_credentials(credentials)
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(APITokenRequest)
        .join(User, User.id == APITokenRequest.user_id)
        .where(
            APITokenRequest.token_hash == token_hash,
            APITokenRequest.status == TokenStatus.approved,
            APITokenRequest.retrieved_at.is_not(None),
            (APITokenRequest.expires_at.is_(None)) | (APITokenRequest.expires_at > now),
            User.deleted_at.is_(None),
            User.email_verified_at.is_not(None),
        )
    )
    token_request = result.scalar_one_or_none()
    if token_request is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token_request


async def get_api_key_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: AsyncSession = Depends(get_async_db),
) -> User:
    token_hash = _hash_credentials(credentials)
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(User)
        .join(APITokenRequest, APITokenRequest.user_id == User.id)
        .where(
            APITokenRequest.token_hash == token_hash,
            APITokenRequest.status == TokenStatus.approved,
            APITokenRequest.retrieved_at.is_not(None),
            (APITokenRequest.expires_at.is_(None)) | (APITokenRequest.expires_at > now),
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
