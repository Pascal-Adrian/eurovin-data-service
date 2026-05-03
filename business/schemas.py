from pydantic import BaseModel, Field, field_validator

from business.contants import EU_COUNTRY_CODES, VAT_PATTERN, PHONE_PATTERN


class BusinessDetailsCreate(BaseModel):
    company_name: str = Field(min_length=1, max_length=255)
    vat_number: str = Field(min_length=4, max_length=20)
    registration_number: str = Field(min_length=1, max_length=100)
    legal_form: str = Field(min_length=1, max_length=50)
    street_address: str = Field(min_length=1, max_length=255)
    city: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=1, max_length=20)
    country: str = Field(min_length=2, max_length=2)
    phone: str = Field(min_length=7, max_length=20)

    @field_validator("country")
    @classmethod
    def must_be_eu_country(cls, v: str) -> str:
        code = v.upper()
        if code not in EU_COUNTRY_CODES:
            raise ValueError("Country must be an EU member state (ISO 3166-1 alpha-2)")
        return code

    @field_validator("vat_number")
    @classmethod
    def valid_eu_vat(cls, v: str) -> str:
        normalized = v.upper().replace(" ", "").replace("-", "")
        if not VAT_PATTERN.match(normalized):
            raise ValueError("Invalid EU VAT number format")
        return normalized

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v: str) -> str:
        if not PHONE_PATTERN.match(v):
            raise ValueError("Phone must be in E.164 format (e.g. +40712345678)")
        return v


class BusinessDetailsResponse(BaseModel):
    company_name: str
    vat_number: str
    registration_number: str
    legal_form: str
    street_address: str
    city: str
    postal_code: str
    country: str
    phone: str

    model_config = {"from_attributes": True}
