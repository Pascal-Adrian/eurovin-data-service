from datetime import date, datetime, timezone
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from api_keys.models import APIKeyStatus
from auth.schemas import UserResponse


class APIKeyCreate(BaseModel):
    expire_date: date | None = Field(None)

    @field_validator("expire_date")
    @classmethod
    def expire_date_must_be_future(cls, v: date | None) -> date | None:
        if v is not None and v <= datetime.now(timezone.utc).date():
            raise ValueError("expire_date must be in the future")
        return v


class APIKeyResponse(BaseModel):
    id: UUID
    status: APIKeyStatus
    requested_expire_date: date | None
    created_at: datetime
    expires_at: datetime | None
    cancelled_at: datetime | None
    revoked_at: datetime | None

    model_config = {"from_attributes": True}


class AdminAPIKeyResponse(APIKeyResponse):
    user: UserResponse
    reviewer: UserResponse | None


class APIKeyCreateResponse(APIKeyResponse):
    key: str
    warning: str = "Store this key securely. It will not be shown again."