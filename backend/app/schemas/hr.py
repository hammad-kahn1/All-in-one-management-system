"""Validated inputs for HR and payroll APIs."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DepartmentInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    budget: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)


class EmployeeInput(BaseModel):
    branch_id: UUID
    employee_number: str | None = Field(default=None, max_length=40)
    user_id: UUID | None = None
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    emergency_contact: dict = Field(default_factory=dict)
    department_id: UUID | None = None
    designation: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=120)
    manager_id: UUID | None = None
    employment_type: str = Field(default="full_time", max_length=40)
    joining_date: date
    documents: list[dict] = Field(default_factory=list)


class AttendanceInput(BaseModel):
    employee_id: UUID
    branch_id: UUID
    work_date: date
    check_in: datetime | None = None
    check_out: datetime | None = None
    status: str = "present"
    notes: str | None = None

    @model_validator(mode="after")
    def hours_valid(self):
        if self.status not in {"present", "absent", "leave", "holiday"}:
            raise ValueError("Unknown attendance status")
        if self.check_in and self.check_out and self.check_out < self.check_in:
            raise ValueError("Check-out cannot precede check-in")
        return self


class LeaveTypeInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=100)
    annual_allowance: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2)
    is_paid: bool = True


class LeaveInput(BaseModel):
    employee_id: UUID
    leave_type_id: UUID
    start_date: date
    end_date: date
    days: Decimal = Field(gt=0, max_digits=8, decimal_places=2)
    reason: str | None = None

    @model_validator(mode="after")
    def dates_valid(self):
        if self.end_date < self.start_date:
            raise ValueError("Leave end date cannot precede start date")
        return self


class SalaryInput(BaseModel):
    employee_id: UUID
    currency: str = Field(min_length=3, max_length=3)
    basic_salary: Decimal = Field(ge=0, max_digits=18, decimal_places=6)
    allowances: dict[str, Decimal] = Field(default_factory=dict)
    deductions: dict[str, Decimal] = Field(default_factory=dict)
    employer_contributions: dict[str, Decimal] = Field(default_factory=dict)
    effective_from: date


class PayrollInput(BaseModel):
    period_start: date
    period_end: date
    branch_id: UUID | None = None

    @model_validator(mode="after")
    def dates_valid(self):
        if self.period_end < self.period_start:
            raise ValueError("Payroll end date cannot precede start date")
        return self


class LoanInput(BaseModel):
    employee_id: UUID
    principal: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    installment: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
