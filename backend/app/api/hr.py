"""Tenant- and branch-enforced HR, leave, attendance, and payroll workflows."""
from datetime import UTC, datetime
import calendar
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from datetime import date
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import Account, Attendance, Department, Employee, EmployeeHistory, EmployeeLoan, LeaveRequest, LeaveType, PayrollLine, PayrollRun, SalaryStructure, JournalEntry
from app.schemas.hr import AttendanceInput, DepartmentInput, EmployeeInput, LeaveInput, LeaveTypeInput, LoanInput, PayrollInput, SalaryInput
from app.services.accounting import create_journal_entry, post_journal_entry
from app.services.audit import add_audit_event

router = APIRouter(prefix="/api/v1/hr", tags=["HR and payroll"])
CENT = Decimal("0.01")


def _branch_check(tenant: TenantAuthorizationContext, branch_id: UUID | None):
    if tenant.branch_id is not None and branch_id != tenant.branch_id:
        raise HTTPException(403, "This record is outside your branch scope")


async def _save(session: AsyncSession):
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "The record conflicts with an existing HR record") from exc


async def _employee(session: AsyncSession, tenant: TenantAuthorizationContext, employee_id: UUID, *, lock=False) -> Employee:
    stmt = select(Employee).where(Employee.id == employee_id, Employee.organization_id == tenant.organization_id)
    if lock:
        stmt = stmt.with_for_update()
    employee = await session.scalar(stmt)
    if employee is None:
        raise HTTPException(404, "Employee not found")
    _branch_check(tenant, employee.branch_id)
    return employee


@router.get("/employees")
async def employees(search: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.read")), session: AsyncSession = Depends(get_session)):
    stmt = select(Employee).where(Employee.organization_id == tenant.organization_id)
    if tenant.branch_id:
        stmt = stmt.where(Employee.branch_id == tenant.branch_id)
    if search:
        p = f"%{search.strip()}%"
        stmt = stmt.where(Employee.employee_number.ilike(p) | Employee.first_name.ilike(p) | Employee.last_name.ilike(p) | Employee.email.ilike(p))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list((await session.scalars(stmt.order_by(Employee.employee_number).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/employees", status_code=201)
async def create_employee(payload: EmployeeInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.manage")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, payload.branch_id)
    number = payload.employee_number or f"EMP-{__import__('uuid').uuid4().hex[:10].upper()}"
    data = payload.model_dump(exclude={"employee_number"})
    emp = Employee(organization_id=tenant.organization_id, employee_number=number, **data)
    session.add(emp)
    await session.flush()
    session.add(EmployeeHistory(organization_id=tenant.organization_id, employee_id=emp.id, changed_by=tenant.auth.user.id, event="created", details={"employee_number": number}))
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="employee.created", entity_type="employee", entity_id=emp.id)
    await _save(session)
    return emp


@router.get("/employees/{employee_id}")
async def employee_detail(employee_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.read")), session: AsyncSession = Depends(get_session)):
    emp = await _employee(session, tenant, employee_id)
    history = list((await session.scalars(select(EmployeeHistory).where(EmployeeHistory.organization_id == tenant.organization_id, EmployeeHistory.employee_id == emp.id).order_by(EmployeeHistory.created_at.desc()))).all())
    return {"employee": emp, "history": history}


@router.patch("/employees/{employee_id}/status")
async def employee_status(employee_id: UUID, status: str, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.manage")), session: AsyncSession = Depends(get_session)):
    if status not in {"active", "suspended", "resigned", "terminated"}:
        raise HTTPException(422, "Invalid employment status")
    emp = await _employee(session, tenant, employee_id, lock=True)
    old = emp.status
    emp.status = status
    emp.termination_date = datetime.now(UTC).date() if status in {"resigned", "terminated"} else None
    session.add(EmployeeHistory(organization_id=tenant.organization_id, employee_id=emp.id, changed_by=tenant.auth.user.id, event="status_changed", details={"from": old, "to": status}))
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="employee.status_changed", entity_type="employee", entity_id=emp.id, metadata={"from": old, "to": status})
    await _save(session)
    return emp


@router.get("/departments")
async def departments(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.read")), session: AsyncSession = Depends(get_session)):
    rows = list((await session.scalars(select(Department).where(Department.organization_id == tenant.organization_id).order_by(Department.name))).all())
    return {"items": rows, "total": len(rows)}


@router.post("/departments", status_code=201)
async def create_department(payload: DepartmentInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.departments.manage")), session: AsyncSession = Depends(get_session)):
    row = Department(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(row)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.department.created", entity_type="hr_department", entity_id=row.id)
    await _save(session)
    return row


@router.post("/attendance", status_code=201)
async def record_attendance(payload: AttendanceInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.attendance.manage")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, payload.branch_id)
    emp = await _employee(session, tenant, payload.employee_id)
    if emp.branch_id != payload.branch_id:
        raise HTTPException(422, "Attendance branch must match employee branch")
    hours = Decimal("0")
    if payload.check_in and payload.check_out:
        hours = Decimal(str((payload.check_out - payload.check_in).total_seconds())) / Decimal(3600)
        hours = hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    row = Attendance(organization_id=tenant.organization_id, working_hours=hours, overtime_hours=max(hours - Decimal("8"), Decimal(0)), **payload.model_dump())
    session.add(row)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.attendance.recorded", entity_type="attendance", entity_id=row.id)
    await _save(session)
    return row


@router.get("/attendance")
async def attendance(date_from: date | None = None, date_to: date | None = None, employee_id: UUID | None = None, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.read")), session: AsyncSession = Depends(get_session)):
    stmt = select(Attendance).where(Attendance.organization_id == tenant.organization_id)
    if tenant.branch_id:
        stmt = stmt.where(Attendance.branch_id == tenant.branch_id)
    if date_from:
        stmt = stmt.where(Attendance.work_date >= date_from)
    if date_to:
        stmt = stmt.where(Attendance.work_date <= date_to)
    if employee_id:
        stmt = stmt.where(Attendance.employee_id == employee_id)
    rows = list((await session.scalars(stmt.order_by(Attendance.work_date.desc()))).all())
    return {"items": rows, "total": len(rows)}


@router.get("/leave-types")
async def leave_types(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.read")), session: AsyncSession = Depends(get_session)):
    rows = list((await session.scalars(select(LeaveType).where(LeaveType.organization_id == tenant.organization_id, LeaveType.is_active.is_(True)))).all())
    return {"items": rows, "total": len(rows)}


@router.post("/leave-types", status_code=201)
async def create_leave_type(payload: LeaveTypeInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.leave.manage")), session: AsyncSession = Depends(get_session)):
    row = LeaveType(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(row)
    await _save(session)
    return row


@router.post("/leave-requests", status_code=201)
async def apply_leave(payload: LeaveInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.leave.manage")), session: AsyncSession = Depends(get_session)):
    await _employee(session, tenant, payload.employee_id)
    lt = await session.scalar(select(LeaveType).where(LeaveType.id == payload.leave_type_id, LeaveType.organization_id == tenant.organization_id, LeaveType.is_active.is_(True)))
    if lt is None:
        raise HTTPException(422, "Leave type is invalid for this organization")
    row = LeaveRequest(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(row)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.leave.applied", entity_type="leave_request", entity_id=row.id)
    await _save(session)
    return row


@router.post("/self/leave-requests", status_code=201)
async def self_apply_leave(payload: LeaveInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.self_service")), session: AsyncSession = Depends(get_session)):
    employee = await session.scalar(select(Employee).where(Employee.organization_id == tenant.organization_id, Employee.user_id == tenant.auth.user.id))
    if employee is None:
        raise HTTPException(404, "No employee profile is linked to this account")
    if employee.id != payload.employee_id:
        raise HTTPException(403, "Employees may apply for leave only for their own profile")
    leave_type = await session.scalar(select(LeaveType).where(LeaveType.id == payload.leave_type_id, LeaveType.organization_id == tenant.organization_id, LeaveType.is_active.is_(True)))
    if leave_type is None:
        raise HTTPException(422, "Leave type is invalid for this organization")
    row = LeaveRequest(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(row)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.leave.self_applied", entity_type="leave_request", entity_id=row.id)
    await _save(session)
    return row


@router.get("/leave-requests")
async def leave_requests(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("employees.read")), session: AsyncSession = Depends(get_session)):
    stmt = select(LeaveRequest).where(LeaveRequest.organization_id == tenant.organization_id)
    if tenant.branch_id:
        stmt = stmt.join(Employee, Employee.id == LeaveRequest.employee_id).where(Employee.branch_id == tenant.branch_id)
    rows = list((await session.scalars(stmt.order_by(LeaveRequest.created_at.desc()))).all())
    return {"items": rows, "total": len(rows)}


@router.patch("/leave-requests/{request_id}/review")
async def review_leave(request_id: UUID, decision: str, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.leave.approve")), session: AsyncSession = Depends(get_session)):
    row = await session.scalar(select(LeaveRequest).where(LeaveRequest.id == request_id, LeaveRequest.organization_id == tenant.organization_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Leave request not found")
    await _employee(session, tenant, row.employee_id, lock=True)
    if row.status != "pending" or decision not in {"approved", "rejected"}:
        raise HTTPException(409, "Only pending leave requests can be approved or rejected")
    if decision == "approved":
        leave_type = await session.get(LeaveType, row.leave_type_id)
        allowance = leave_type.annual_allowance
        if allowance is not None:
            used = await session.scalar(select(func.coalesce(func.sum(LeaveRequest.days), 0)).where(LeaveRequest.organization_id == row.organization_id, LeaveRequest.employee_id == row.employee_id, LeaveRequest.leave_type_id == row.leave_type_id, LeaveRequest.status == "approved")) or 0
            if Decimal(str(used)) + row.days > allowance:
                raise HTTPException(422, "Approved leave would exceed the configured allowance")
    row.status = decision
    row.reviewed_by = tenant.auth.user.id
    row.reviewed_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action=f"hr.leave.{decision}", entity_type="leave_request", entity_id=row.id)
    await _save(session)
    return row


@router.post("/salary-structures", status_code=201)
async def set_salary(payload: SalaryInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.salary.manage")), session: AsyncSession = Depends(get_session)):
    await _employee(session, tenant, payload.employee_id)
    if any(Decimal(str(v)) < 0 for values in (payload.allowances, payload.deductions, payload.employer_contributions) for v in values.values()):
        raise HTTPException(422, "Salary components must be non-negative")
    data = payload.model_dump()
    for key in ("allowances", "deductions", "employer_contributions"):
        data[key] = {name: str(value) for name, value in data[key].items()}
    data["currency"] = data["currency"].upper()
    row = SalaryStructure(organization_id=tenant.organization_id, **data)
    session.add(row)
    await _save(session)
    return row


def _component_sum(values: dict) -> Decimal:
    return sum((Decimal(str(v)) for v in values.values()), Decimal("0"))


@router.post("/payroll-runs", status_code=201)
async def process_payroll(payload: PayrollInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("payroll.manage")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, payload.branch_id)
    if payload.period_start.day != 1 or payload.period_end.day != calendar.monthrange(payload.period_end.year, payload.period_end.month)[1] or (payload.period_start.year, payload.period_start.month) != (payload.period_end.year, payload.period_end.month):
        raise HTTPException(422, "Payroll periods must cover one complete calendar month")
    run = PayrollRun(organization_id=tenant.organization_id, branch_id=payload.branch_id, period_start=payload.period_start, period_end=payload.period_end, processed_by=tenant.auth.user.id)
    session.add(run)
    await session.flush()
    stmt = select(Employee, SalaryStructure).join(SalaryStructure, SalaryStructure.employee_id == Employee.id).where(Employee.organization_id == tenant.organization_id, Employee.status == "active", SalaryStructure.is_active.is_(True), SalaryStructure.effective_from <= payload.period_end)
    if payload.branch_id:
        stmt = stmt.where(Employee.branch_id == payload.branch_id)
    rows = (await session.execute(stmt)).all()
    if not rows:
        raise HTTPException(422, "No active employees have an effective salary structure")
    totals = {"basic": Decimal(0), "allowances": Decimal(0), "deductions": Decimal(0), "net": Decimal(0)}
    for emp, salary in rows:
        basic = Decimal(salary.basic_salary).quantize(CENT, rounding=ROUND_HALF_UP)
        allow = _component_sum(salary.allowances).quantize(CENT, rounding=ROUND_HALF_UP)
        deduct = _component_sum(salary.deductions).quantize(CENT, rounding=ROUND_HALF_UP)
        # Scheduled loan installments are captured once in this payroll line; balance changes only on finalization.
        loan_rows = list((await session.scalars(select(EmployeeLoan).where(EmployeeLoan.organization_id == tenant.organization_id, EmployeeLoan.employee_id == emp.id, EmployeeLoan.status == "approved", EmployeeLoan.outstanding > 0).with_for_update())).all())
        loan_amount = sum((min(Decimal(x.installment), Decimal(x.outstanding)) for x in loan_rows), Decimal(0))
        deduct += loan_amount
        net = basic + allow - deduct
        if net < 0:
            raise HTTPException(422, f"Deductions exceed gross salary for employee {emp.employee_number}")
        for key, value in (("basic", basic), ("allowances", allow), ("deductions", deduct), ("net", net)):
            totals[key] += value
        session.add(PayrollLine(organization_id=tenant.organization_id, payroll_run_id=run.id, employee_id=emp.id, basic=basic, allowances=allow, deductions=deduct, net=net, details={"salary_deductions": salary.deductions, "loan_deduction": str(loan_amount)}))
    run.totals = {k: str(v.quantize(CENT, rounding=ROUND_HALF_UP)) for k, v in totals.items()}
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.payroll.processed", entity_type="payroll_run", entity_id=run.id, metadata=run.totals)
    await _save(session)
    return {"run": run, "items": await payroll_lines(run.id, tenant, session)}


async def payroll_lines(run_id: UUID, tenant: TenantAuthorizationContext, session: AsyncSession):
    return list((await session.scalars(select(PayrollLine).where(PayrollLine.payroll_run_id == run_id, PayrollLine.organization_id == tenant.organization_id))).all())


@router.get("/payroll-runs")
async def payroll_runs(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("payroll.manage")), session: AsyncSession = Depends(get_session)):
    stmt = select(PayrollRun).where(PayrollRun.organization_id == tenant.organization_id)
    if tenant.branch_id:
        stmt = stmt.where(PayrollRun.branch_id == tenant.branch_id)
    rows = list((await session.scalars(stmt.order_by(PayrollRun.period_start.desc()))).all())
    return {"items": rows, "total": len(rows)}


@router.patch("/payroll-runs/{run_id}/approve")
async def approve_payroll(run_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.payroll.approve")), session: AsyncSession = Depends(get_session)):
    run = await session.scalar(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == tenant.organization_id).with_for_update())
    if run is None:
        raise HTTPException(404, "Payroll run not found")
    _branch_check(tenant, run.branch_id)
    if run.status != "draft":
        raise HTTPException(409, "Only draft payroll can be approved")
    run.status = "approved"
    run.approved_by = tenant.auth.user.id
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.payroll.approved", entity_type="payroll_run", entity_id=run.id)
    await _save(session)
    return run


@router.post("/payroll-runs/{run_id}/finalize")
async def finalize_payroll(run_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("payroll.manage")), session: AsyncSession = Depends(get_session)):
    run = await session.scalar(select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.organization_id == tenant.organization_id).with_for_update())
    if run is None:
        raise HTTPException(404, "Payroll run not found")
    _branch_check(tenant, run.branch_id)
    if run.status != "approved" or run.journal_entry_id:
        raise HTTPException(409, "Payroll must be approved and not previously finalized")
    totals = {k: Decimal(v) for k, v in run.totals.items()}
    gross = totals["basic"] + totals["allowances"]
    deductions = totals["deductions"]
    account_rows = (await session.scalars(select(Account).where(Account.organization_id == tenant.organization_id, Account.system_role.in_(["payroll_expense", "payroll_payable", "payroll_deductions_payable"]), Account.is_active.is_(True), Account.allow_posting.is_(True)))).all()
    roles = {a.system_role: a for a in account_rows}
    if "payroll_expense" not in roles or "payroll_payable" not in roles or (deductions > 0 and "payroll_deductions_payable" not in roles):
        raise HTTPException(422, "Configure active posting accounts for payroll expense, payroll payable, and payroll deductions payable")
    lines = [{"account_id": roles["payroll_expense"].id, "description": "Gross payroll expense", "debit": gross, "credit": Decimal(0)}, {"account_id": roles["payroll_payable"].id, "description": "Net salaries payable", "debit": Decimal(0), "credit": totals["net"]}]
    if deductions:
        lines.append({"account_id": roles["payroll_deductions_payable"].id, "description": "Payroll deductions payable", "debit": Decimal(0), "credit": deductions})
    entry = await create_journal_entry(session, organization_id=tenant.organization_id, branch_id=run.branch_id, entry_date=run.period_end, journal_type="payroll", description=f"Payroll {run.period_start} to {run.period_end}", reference=str(run.id), currency=None, idempotency_key=f"payroll:{run.id}", lines=lines, created_by=tenant.auth.user.id, source_type="payroll_run", source_id=run.id)
    await post_journal_entry(session, entry, tenant.auth.user.id)
    run.journal_entry_id = entry.id
    run.status = "finalized"
    run.finalized_at = datetime.now(UTC)
    for pline in await payroll_lines(run.id, tenant, session):
        loan_amount = Decimal(pline.details.get("loan_deduction", "0"))
        if loan_amount:
            loans = list((await session.scalars(select(EmployeeLoan).where(EmployeeLoan.organization_id == tenant.organization_id, EmployeeLoan.employee_id == pline.employee_id, EmployeeLoan.status == "approved", EmployeeLoan.outstanding > 0).with_for_update())).all())
            remaining = loan_amount
            for loan in loans:
                applied = min(remaining, Decimal(loan.installment), Decimal(loan.outstanding))
                loan.outstanding -= applied
                loan.repayments = [*loan.repayments, {"date": run.period_end.isoformat(), "amount": str(applied), "payroll_run_id": str(run.id)}]
                if loan.outstanding == 0:
                    loan.status = "closed"
                remaining -= applied
                if remaining <= 0:
                    break
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="hr.payroll.finalized", entity_type="payroll_run", entity_id=run.id, metadata={"journal_entry_id": str(entry.id)})
    await _save(session)
    return {"run": run, "journal_entry": entry}


@router.post("/loans", status_code=201)
async def request_loan(payload: LoanInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.loans.manage")), session: AsyncSession = Depends(get_session)):
    await _employee(session, tenant, payload.employee_id)
    row = EmployeeLoan(organization_id=tenant.organization_id, outstanding=payload.principal, **payload.model_dump())
    session.add(row)
    await _save(session)
    return row


@router.patch("/loans/{loan_id}/approve")
async def approve_loan(loan_id: UUID, decision: str = "approved", organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.loans.manage")), session: AsyncSession = Depends(get_session)):
    row = await session.scalar(select(EmployeeLoan).where(EmployeeLoan.id == loan_id, EmployeeLoan.organization_id == tenant.organization_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Loan not found")
    await _employee(session, tenant, row.employee_id)
    if row.status != "pending" or decision not in {"approved", "rejected"}:
        raise HTTPException(409, "Only pending loans can be approved or rejected")
    row.status = decision
    row.approved_by = tenant.auth.user.id
    await _save(session)
    return row


@router.get("/self")
async def self_service(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("hr.self_service")), session: AsyncSession = Depends(get_session)):
    emp = await session.scalar(select(Employee).where(Employee.organization_id == tenant.organization_id, Employee.user_id == tenant.auth.user.id))
    if emp is None:
        raise HTTPException(404, "No employee profile is linked to this account")
    attendance_rows = list((await session.scalars(select(Attendance).where(Attendance.organization_id == tenant.organization_id, Attendance.employee_id == emp.id).order_by(Attendance.work_date.desc()).limit(100))).all())
    leave_rows = list((await session.scalars(select(LeaveRequest).where(LeaveRequest.organization_id == tenant.organization_id, LeaveRequest.employee_id == emp.id).order_by(LeaveRequest.created_at.desc()))).all())
    payslips = list((await session.execute(select(PayrollLine, PayrollRun).join(PayrollRun, PayrollRun.id == PayrollLine.payroll_run_id).where(PayrollLine.organization_id == tenant.organization_id, PayrollLine.employee_id == emp.id, PayrollRun.status == "finalized").order_by(PayrollRun.period_start.desc()))).all())
    return {"employee": emp, "attendance": attendance_rows, "leave_requests": leave_rows, "payslips": [{"line": l, "period_start": r.period_start, "period_end": r.period_end} for l, r in payslips]}
