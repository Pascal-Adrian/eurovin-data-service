from datetime import date, datetime, timezone
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from api_keys.models import APIKeyStatus


class APIKeyRequestCreate(BaseModel):
    description: str | None = Field(None, max_length=500)
    expire_date: date | None = Field(None)

    @field_validator("expire_date")
    @classmethod
    def expire_date_must_be_future(cls, v: date | None) -> date | None:
        if v is not None and v <= datetime.now(timezone.utc).date():
            raise ValueError("expire_date must be in the future")
        return v


class APIKeyRequestResponse(BaseModel):
    id: UUID
    status: APIKeyStatus
    description: str | None
    created_at: datetime
    approved_at: datetime | None
    rejected_at: datetime | None
    retrieved_at: datetime | None
    expires_at: datetime | None
    cancelled_at: datetime | None
    revoked_at: datetime | None
    requested_expire_date: date | None

    model_config = {"from_attributes": True}


class AdminAPIKeyRequestResponse(APIKeyRequestResponse):
    user_id: UUID
    user_email: str
    reviewed_by: UUID | None
    reviewed_by_email: str | None


class APIKeyRetrieveResponse(BaseModel):
    key: str
    warning: str = "Store this key securely. It will not be shown again."
