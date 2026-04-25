import asyncio
import base64
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from authlib.jose import JsonWebToken
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from uuid6 import UUID

from db import get_async_db
from dependencies.rate_limiter import IPRateLimiter
from auth.models import User
from redis_client import redis_client
from auth.schemas import (
    LoginRequest,
    RegisterRequest,
    ResendVerificationRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from services.mail import send_verification_email
from settings import get_settings

logger = logging.getLogger(__name__)

AuthRouter = APIRouter(prefix="/auth", tags=["Auth"])

_DUMMY_HASH = bcrypt.hashpw(b"__sentinel__", bcrypt.gensalt()).decode("utf-8")

_settings = get_settings()
_jwt = JsonWebToken([_settings.jwt_algorithm])


def _parse_rate_limit(value: str) -> tuple[int, float]:
    limit, window = value.split(":")
    return int(limit), float(window)


_resend_limit, _resend_window = _parse_rate_limit(
    _settings.resend_verification_rate_limit
)
_resend_limiter = IPRateLimiter(
    limit=_resend_limit, window=_resend_window, name="resend_verification"
)

_login_limit, _login_window = _parse_rate_limit(_settings.login_rate_limit)
_login_limiter = IPRateLimiter(limit=_login_limit, window=_login_window, name="login")

_reg_limit, _reg_window = _parse_rate_limit(_settings.register_rate_limit)
_register_limiter = IPRateLimiter(limit=_reg_limit, window=_reg_window, name="register")

_refresh_limit, _refresh_window = _parse_rate_limit(_settings.refresh_rate_limit)
_refresh_limiter = IPRateLimiter(
    limit=_refresh_limit, window=_refresh_window, name="refresh"
)

_verify_email_limit, _verify_email_window = _parse_rate_limit(
    _settings.verify_email_rate_limit
)
_verify_email_limiter = IPRateLimiter(
    limit=_verify_email_limit, window=_verify_email_window, name="verify_email"
)


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt()).decode("utf-8")


def _verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(_prehash(plain), hashed.encode("utf-8"))


def _create_token(user_id) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=_settings.jwt_expire_minutes)
    header = {"alg": _settings.jwt_algorithm}
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_hex(16),
    }
    return _jwt.encode(header, payload, _settings.jwt_secret.get_secret_value()).decode(
        "utf-8"
    )


def _create_verification_token(email: str, jti: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(hours=24)
    header = {"alg": _settings.jwt_algorithm}
    payload = {
        "sub": email,
        "purpose": "email_verification",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return _jwt.encode(header, payload, _settings.jwt_secret.get_secret_value()).decode(
        "utf-8"
    )


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        secure=_settings.cookie_secure,
        max_age=_settings.jwt_expire_minutes * 60,
        samesite="lax",
    )


def _create_refresh_token(user_id, jti: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=_settings.jwt_refresh_expire_days)
    header = {"alg": _settings.jwt_algorithm}
    payload = {
        "sub": str(user_id),
        "purpose": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return _jwt.encode(header, payload, _settings.jwt_secret.get_secret_value()).decode(
        "utf-8"
    )


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key="refresh_token",
        value=token,
        httponly=True,
        secure=_settings.cookie_secure,
        max_age=_settings.jwt_refresh_expire_days * 86400,
        samesite="lax",
        path="/auth",
    )


async def _issue_tokens(response: Response, user_id) -> str:
    access_token = _create_token(user_id)
    _set_auth_cookie(response, access_token)

    refresh_jti = secrets.token_hex(16)
    refresh_token = _create_refresh_token(user_id, refresh_jti)
    ttl = _settings.jwt_refresh_expire_days * 86400
    await redis_client.setex(f"refresh_token:{refresh_jti}", ttl, str(user_id))
    _set_refresh_cookie(response, refresh_token)

    return access_token


@AuthRouter.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_register_limiter)],
)
async def register(
    body: RegisterRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(User).where(User.email == body.email, User.deleted_at.is_(None))
    )
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )

    jti = secrets.token_hex(32)
    user = User(
        email=body.email,
        password_hash=_hash_password(body.password),
        verification_jti=jti,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )
    await db.refresh(user)

    verification_token = _create_verification_token(user.email, jti)
    background_tasks.add_task(
        _send_verification_email_safe, user.email, verification_token
    )

    token = await _issue_tokens(response, user.id)
    return TokenResponse(access_token=token)


async def _send_verification_email_safe(email: str, token: str) -> None:
    try:
        await asyncio.to_thread(send_verification_email, email, token)
    except Exception:
        logger.exception("Failed to send verification email to %s", email)


@AuthRouter.post("/verify-email", dependencies=[Depends(_verify_email_limiter)])
async def verify_email(
    body: VerifyEmailRequest,
    response: Response,
    db: AsyncSession = Depends(get_async_db),
):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"

    try:
        claims = _jwt.decode(body.token, _settings.jwt_secret.get_secret_value())
        claims.validate()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired token"
        )

    if claims.get("purpose") != "email_verification":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token"
        )

    email = claims["sub"]
    result = await db.execute(
        select(User).where(User.email == email, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if user.email_verified_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already verified"
        )

    if user.verification_jti != claims.get("jti"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired token"
        )

    user.email_verified_at = datetime.now(timezone.utc)
    user.verification_jti = None
    await db.commit()
    return {"message": "Email verified successfully"}


@AuthRouter.post(
    "/resend-verification",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(_resend_limiter)],
)
async def resend_verification(
    body: ResendVerificationRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.execute(
        select(User).where(User.email == body.email, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if user.email_verified_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already verified"
        )

    jti = secrets.token_hex(32)
    verification_token = _create_verification_token(user.email, jti)
    user.verification_jti = jti
    await db.commit()

    background_tasks.add_task(
        _send_verification_email_safe, user.email, verification_token
    )


@AuthRouter.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> None:
    token = request.cookies.get("access_token")
    if token:
        try:
            claims = _jwt.decode(token, _settings.jwt_secret.get_secret_value())
            claims.validate()
            jti = claims.get("jti")
            exp = claims.get("exp")
            if jti and exp:
                ttl = int(exp - datetime.now(timezone.utc).timestamp())
                if ttl > 0:
                    await redis_client.setex(f"token_blacklist:{jti}", ttl, "1")
        except Exception:
            pass

    refresh_token = request.cookies.get("refresh_token")
    if refresh_token:
        try:
            claims = _jwt.decode(refresh_token, _settings.jwt_secret.get_secret_value())
            claims.validate()
            jti = claims.get("jti")
            if jti:
                await redis_client.delete(f"refresh_token:{jti}")
        except Exception:
            pass

    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/auth")


@AuthRouter.post(
    "/login", response_model=TokenResponse, dependencies=[Depends(_login_limiter)]
)
async def login(
    body: LoginRequest, response: Response, db: AsyncSession = Depends(get_async_db)
):
    result = await db.execute(
        select(User).where(User.email == body.email, User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()

    if user is None:
        _verify_password(body.password, _DUMMY_HASH)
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

    token = await _issue_tokens(response, user.id)
    return TokenResponse(access_token=token)


@AuthRouter.post(
    "/refresh", response_model=TokenResponse, dependencies=[Depends(_refresh_limiter)]
)
async def refresh(
    request: Request, response: Response, db: AsyncSession = Depends(get_async_db)
):
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    try:
        claims = _jwt.decode(token, _settings.jwt_secret.get_secret_value())
        claims.validate()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        )

    if claims.get("purpose") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        )

    jti = claims.get("jti")
    if not jti:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        )

    stored = await redis_client.get(f"refresh_token:{jti}")
    if not stored or stored != claims["sub"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        )

    result = await db.execute(
        select(User).where(User.id == UUID(claims["sub"]), User.deleted_at.is_(None))
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    # Rotate: issue new tokens first, then invalidate the old one
    access_token = await _issue_tokens(response, user.id)
    await redis_client.delete(f"refresh_token:{jti}")
    return TokenResponse(access_token=access_token)
