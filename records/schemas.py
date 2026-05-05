import re
from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ServiceActionPublicResponse(BaseModel):
    code: int
    name: str

    model_config = {"from_attributes": True}


class ServiceActionAdminResponse(ServiceActionPublicResponse):
    id: UUID


class ServiceActionCreate(BaseModel):
    code: int = Field(..., ge=0)
    name: str = Field(..., min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_must_be_normalized(cls, v: str) -> str:
        if not re.match(r"^[a-z][a-z0-9_]*$", v):
            raise ValueError(
                "name must be lowercase alphanumeric with underscores, starting with a letter"
            )
        return v


def _validate_vin(v: str) -> str:
    if not re.match(r"^[A-HJ-NPR-Z0-9]{17}$", v.upper()):
        raise ValueError("VIN must be 17 alphanumeric characters (I, O, Q not allowed)")
    return v.upper()


class RecordCreate(BaseModel):
    date: date
    vin: str = Field(..., min_length=17, max_length=17)
    mileage: int | None = Field(None, ge=0)
    service_action_codes: list[int] = []

    @field_validator("vin")
    @classmethod
    def vin_must_be_valid(cls, v: str) -> str:
        return _validate_vin(v)


class RecordSearch(BaseModel):
    vin: str = Field(..., min_length=17, max_length=17)

    @field_validator("vin")
    @classmethod
    def vin_must_be_valid(cls, v: str) -> str:
        return _validate_vin(v)


class RecordResponse(BaseModel):
    date: date
    vin: str
    mileage: int | None
    service_action_codes: list[int]