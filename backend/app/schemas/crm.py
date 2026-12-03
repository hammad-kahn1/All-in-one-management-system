"""Validated customer and supplier API contracts."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator, model_validator


class CRMEntityInput(BaseModel):
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    alternative_phone: str | None = Field(default=None, max_length=40)
    tax_identification_number: str | None = Field(default=None, max_length=100)
    website: HttpUrl | None = None
    category_id: UUID | None = None
    payment_terms: str | None = Field(default=None, max_length=120)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    status: str = "active"
    notes: str | None = Field(default=None, max_length=10_000)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().casefold() if value else None

    @field_validator("phone", "alternative_phone", "tax_identification_number", "payment_terms", "notes", mode="before")
    @classmethod
    def trim_strings(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("website")
    @classmethod
    def website_to_string(cls, value: HttpUrl | None) -> str | None:
        return str(value) if value else None

    @field_validator("currency")
    @classmethod
    def currency_code(cls, value: str) -> str:
        value = value.upper()
        if not value.isalpha():
            raise ValueError("Currency must be a three-letter code")
        return value

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in {"active", "inactive"}:
            raise ValueError("Status must be active or inactive")
        return value


class CustomerCreate(CRMEntityInput):
    customer_type: str = "company"
    full_name: str | None = Field(default=None, max_length=200)
    company_name: str | None = Field(default=None, max_length=200)
    credit_limit: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)

    @model_validator(mode="after")
    def validate_customer_name(self):
        if self.customer_type not in {"individual", "company"}:
            raise ValueError("Customer type must be individual or company")
        self.full_name = self.full_name.strip() if self.full_name else None
        self.company_name = self.company_name.strip() if self.company_name else None
        if self.customer_type == "individual" and (not self.full_name or self.company_name):
            raise ValueError("Individuals need a full name and cannot have a company name")
        if self.customer_type == "company" and not self.company_name:
            raise ValueError("Companies need a company name")
        return self


class SupplierCreate(CRMEntityInput):
    company_name: str = Field(min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=200)

    @field_validator("company_name", "contact_person", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class CustomerResponse(BaseModel):
    id: UUID
    organization_id: UUID
    code: str
    customer_type: str
    full_name: str | None
    company_name: str | None
    email: EmailStr | None
    phone: str | None
    alternative_phone: str | None
    tax_identification_number: str | None
    website: str | None
    category_id: UUID | None
    credit_limit: Decimal
    currency: str
    payment_terms: str | None
    status: str
    notes: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class SupplierResponse(BaseModel):
    id: UUID
    organization_id: UUID
    code: str
    company_name: str
    contact_person: str | None
    email: EmailStr | None
    phone: str | None
    alternative_phone: str | None
    tax_identification_number: str | None
    website: str | None
    category_id: UUID | None
    payment_terms: str | None
    currency: str
    status: str
    notes: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class EntityPage(BaseModel):
    items: list[CustomerResponse | SupplierResponse]
    total: int
    offset: int
    limit: int


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return value.strip()


class CategoryResponse(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AddressCreate(BaseModel):
    address_type: str = "other"
    street: str = Field(min_length=1, max_length=300)
    city: str = Field(min_length=1, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=32)
    country: str = Field(min_length=2, max_length=2)
    is_default_billing: bool = False
    is_default_shipping: bool = False

    @field_validator("address_type")
    @classmethod
    def valid_address_type(cls, value: str) -> str:
        if value not in {"billing", "shipping", "other"}:
            raise ValueError("Address type must be billing, shipping, or other")
        return value

    @field_validator("country")
    @classmethod
    def country_code(cls, value: str) -> str:
        value = value.strip().upper()
        if not value.isalpha():
            raise ValueError("Country must be a two-letter code")
        return value


class AddressResponse(AddressCreate):
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ContactCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    department: str | None = Field(default=None, max_length=120)
    is_primary: bool = False

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().casefold() if value else None


class ContactResponse(ContactCreate):
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class NoteCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        return value.strip()


class NoteResponse(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID | None = None
    supplier_id: UUID | None = None
    user_id: UUID | None
    body: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ImportResult(BaseModel):
    imported: int
    rejected: int
    errors: list[str]
