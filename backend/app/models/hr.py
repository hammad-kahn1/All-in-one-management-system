"""Tenant-scoped HR, attendance, leave, and payroll records."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, JSON, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

HR_JSON = JSON().with_variant(JSONB, "postgresql")
MONEY = Numeric(18, 6)


class Department(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_departments"
    __table_args__ = (UniqueConstraint("id", "organization_id", name="uq_hr_departments_id_org"), UniqueConstraint("organization_id", "code", name="uq_hr_departments_org_code"), ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"), Index("ix_hr_departments_org", "organization_id"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    budget: Mapped[Decimal | None] = mapped_column(MONEY)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class Employee(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_employees"
    __table_args__ = (UniqueConstraint("id", "organization_id", name="uq_hr_employees_id_org"), UniqueConstraint("organization_id", "employee_number", name="uq_hr_employees_org_number"), ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"), ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["department_id", "organization_id"], ["hr_departments.id", "hr_departments.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["manager_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"), CheckConstraint("status IN ('active','suspended','resigned','terminated')", name="hr_employee_status"), Index("ix_hr_employees_org_branch", "organization_id", "branch_id"), Index("ix_hr_employees_org_status", "organization_id", "status"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_number: Mapped[str] = mapped_column(String(40), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column()
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    address: Mapped[str | None] = mapped_column(String(500))
    emergency_contact: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")
    department_id: Mapped[uuid.UUID | None] = mapped_column()
    designation: Mapped[str | None] = mapped_column(String(120))
    job_title: Mapped[str | None] = mapped_column(String(120))
    manager_id: Mapped[uuid.UUID | None] = mapped_column()
    employment_type: Mapped[str] = mapped_column(String(40), nullable=False, default="full_time", server_default="full_time")
    joining_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    termination_date: Mapped[date | None] = mapped_column(Date)
    documents: Mapped[list] = mapped_column(HR_JSON, nullable=False, default=list, server_default="[]")


class EmployeeHistory(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "hr_employee_history"
    __table_args__ = (ForeignKeyConstraint(["employee_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"), Index("ix_hr_employee_history", "organization_id", "employee_id", "created_at"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column()
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    details: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Attendance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_attendance"
    __table_args__ = (UniqueConstraint("organization_id", "employee_id", "work_date", name="uq_hr_attendance_employee_date"), ForeignKeyConstraint(["employee_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"), CheckConstraint("status IN ('present','absent','leave','holiday')", name="hr_attendance_status"), Index("ix_hr_attendance_org_date", "organization_id", "work_date"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    check_out: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    working_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, server_default="0")
    overtime_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="present", server_default="present")
    correction_status: Mapped[str] = mapped_column(String(16), nullable=False, default="approved", server_default="approved")
    notes: Mapped[str | None] = mapped_column(String(1000))


class LeaveType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_leave_types"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_hr_leave_type_org_code"), ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    annual_allowance: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class LeaveRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_leave_requests"
    __table_args__ = (ForeignKeyConstraint(["employee_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["leave_type_id"], ["hr_leave_types.id"], ondelete="RESTRICT"), ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"), CheckConstraint("end_date >= start_date", name="hr_leave_dates"), CheckConstraint("status IN ('pending','approved','rejected','cancelled')", name="hr_leave_status"), Index("ix_hr_leave_org_status", "organization_id", "status"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    leave_type_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", server_default="pending")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SalaryStructure(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_salary_structures"
    __table_args__ = (UniqueConstraint("organization_id", "employee_id", name="uq_hr_salary_employee"), ForeignKeyConstraint(["employee_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    basic_salary: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    allowances: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")
    deductions: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")
    employer_contributions: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class PayrollRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_payroll_runs"
    __table_args__ = (UniqueConstraint("id", "organization_id", name="uq_hr_payroll_runs_id_org"), UniqueConstraint("organization_id", "period_start", "period_end", name="uq_hr_payroll_period"), ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"), ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["journal_entry_id", "organization_id"], ["journal_entries.id", "journal_entries.organization_id"], ondelete="RESTRICT"), CheckConstraint("status IN ('draft','approved','finalized','reversed')", name="hr_payroll_status"), Index("ix_hr_payroll_org_period", "organization_id", "period_start"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    totals: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column()
    processed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PayrollLine(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "hr_payroll_lines"
    __table_args__ = (UniqueConstraint("payroll_run_id", "employee_id", name="uq_hr_payroll_line_employee"), ForeignKeyConstraint(["payroll_run_id", "organization_id"], ["hr_payroll_runs.id", "hr_payroll_runs.organization_id"], ondelete="RESTRICT"), ForeignKeyConstraint(["employee_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    payroll_run_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    basic: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    allowances: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    deductions: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    net: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    details: Mapped[dict] = mapped_column(HR_JSON, nullable=False, default=dict, server_default="{}")


class EmployeeLoan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hr_employee_loans"
    __table_args__ = (ForeignKeyConstraint(["employee_id", "organization_id"], ["hr_employees.id", "hr_employees.organization_id"], ondelete="RESTRICT"), CheckConstraint("principal > 0 AND installment > 0", name="hr_loan_positive"), CheckConstraint("status IN ('pending','approved','rejected','closed')", name="hr_loan_status"), Index("ix_hr_loans_employee_status", "organization_id", "employee_id", "status"))
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    employee_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    principal: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    installment: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    outstanding: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", server_default="pending")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    repayments: Mapped[list] = mapped_column(HR_JSON, nullable=False, default=list, server_default="[]")
