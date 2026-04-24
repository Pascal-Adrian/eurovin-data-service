import base64
import hashlib
from datetime import datetime, timedelta, timezone

import bcrypt
from authlib.jose import jwt
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from uuid6 import UUID

from db import get_async_db
from models.auth import User
from schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from settings import get_settings

AuthRouter = APIRouter(prefix="/auth", tags=["Auth"])

_settings = get_settings()


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt()).decode("utf-8")


def _verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(_prehash(plain), hashed.encode("utf-8"))


def _create_token(user_id: UUID) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=_settings.jwt_expire_minutes
    )
    header = {"alg": _settings.jwt_algorithm}
    payload = {"sub": str(user_id), "exp": int(expire.timestamp())}
    return jwt.encode(header, payload, _settings.jwt_secret).decode("utf-8")


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        max_age=_settings.jwt_expire_minutes * 60,
        samesite="lax",
    )


@AuthRouter.post(
    "/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED
)
async def register(
    body: RegisterRequest, response: Response, db: AsyncSession = Depends(get_async_db)
):
    result = await db.execute(select(User).where(User.email == body.email, User.deleted_at.is_(None)))
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )

    user = User(email=body.email, password_hash=_hash_password(body.password))
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = _create_token(user.id)
    _set_auth_cookie(response, token)
    return TokenResponse(access_token=token)


@AuthRouter.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest, response: Response, db: AsyncSession = Depends(get_async_db)
):
    result = await db.execute(
        select(User).where(User.email == body.email, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()

    if user is None:
        _verify_password(body.password, "$2b$12$" + "x" * 53)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not _verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = _create_token(user.id)
    _set_auth_cookie(response, token)
    return TokenResponse(access_token=token)
