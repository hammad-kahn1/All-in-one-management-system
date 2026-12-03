"""Organization administration API contracts."""

from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator


class RoleAssignmentInput(BaseModel):
    role_id: UUID
    branch_id: UUID | None = None


class RoleAssignmentRequest(BaseModel):
    assignments: list[RoleAssignmentInput] = Field(min_length=1, max_length=20)


class InviteMemberRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    assignments: list[RoleAssignmentInput] = Field(min_length=1, max_length=20)

    @field_validator("full_name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().casefold()


class MemberRoleResponse(BaseModel):
    id: UUID
    name: str
    branch_id: UUID | None
    branch_name: str | None


class MemberResponse(BaseModel):
    membership_id: UUID
    user_id: UUID
    full_name: str
    email: EmailStr
    is_active: bool
    is_verified: bool
    status: str
    joined_at: datetime | None
    roles: list[MemberRoleResponse]
    last_activity_at: datetime | None = None


class MemberPage(BaseModel):
    items: list[MemberResponse]
    total: int
    member_count: int
    status_counts: dict[str, int]
    offset: int
    limit: int


class RoleCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    permission_keys: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class RoleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    permission_keys: list[str] | None = Field(default=None, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class RoleResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    is_system_role: bool
    member_count: int
    permission_keys: list[str]


class PermissionResponse(BaseModel):
    key: str
    description: str | None
    category: str


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    email: EmailStr | None
    phone: str | None
    address: str | None
    logo_url: str | None
    currency: str
    timezone: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationUpdateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    logo_url: HttpUrl | None = None
    currency: str = Field(min_length=3, max_length=3)
    timezone: str = Field(min_length=1, max_length=64)

    @field_validator("name", "phone", "address", mode="before")
    @classmethod
    def trim_optional_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).strip().casefold() if value else None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError("Enter a valid IANA time zone") from None
        return value


class BranchCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=40)

    @field_validator("name", "address", "phone", mode="before")
    @classmethod
    def trim_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()


class BranchUpdateRequest(BranchCreateRequest):
    is_active: bool = True


class BranchResponse(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    code: str
    address: str | None
    phone: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditLogResponse(BaseModel):
    id: UUID
    user_id: UUID | None
    user_name: str | None
    action: str
    entity_type: str
    entity_id: UUID | None
    metadata: dict[str, object]
    ip_address: str | None
    created_at: datetime


class AuditLogPage(BaseModel):
    items: list[AuditLogResponse]
    total: int
    offset: int
    limit: int


class DashboardMetric(BaseModel):
    value: int | float | None
    available: bool
    label: str
    reason: str | None = None


class PerformancePoint(BaseModel):
    period: str
    revenue: float
    expenses: float


class DashboardOverview(BaseModel):
    organization: OrganizationResponse
    metrics: dict[str, DashboardMetric]
    recent_activity: list[AuditLogResponse]
    monthly_performance: list[PerformancePoint] | None = None
    recent_transactions_available: bool = False
    performance_chart_available: bool = False
