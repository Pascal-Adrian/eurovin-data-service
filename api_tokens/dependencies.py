import hashlib
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.models import User
from db import get_async_db
from api_tokens.models import APITokenRequest, TokenStatus


async def get_api_key_user(
    request: Request, db: AsyncSession = Depends(get_async_db)
) -> User:
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = auth_header.removeprefix("Bearer ").strip()
    token_hash = hashlib.sha256(token.encode()).hexdigest()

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
