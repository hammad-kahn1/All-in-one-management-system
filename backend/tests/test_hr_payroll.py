"""HR and payroll integration coverage against the disposable PostgreSQL schema."""
import uuid
from datetime import UTC, date, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import Account, Branch, Membership, Organization, Permission, Role, RolePermission, User, UserRole, UserSession


async def _client(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    permission_keys = ["employees.read", "employees.manage", "hr.departments.manage", "hr.attendance.manage", "hr.leave.manage", "hr.leave.approve", "hr.salary.manage", "payroll.manage", "hr.payroll.approve", "hr.self_service"]
    async with factory() as session:
        org = Organization(name="HR Test", slug=f"hr-{uuid.uuid4().hex[:10]}")
        user = User(full_name="HR Test User", email=f"hr-{uuid.uuid4().hex[:8]}@example.invalid", password_hash="unused", is_active=True, is_verified=True)
        role = Role(organization=org, name="HR Test Owner", is_system_role=True)
        membership = Membership(organization=org, user=user, status="active")
        session.add_all([org, user, role, membership])
        await session.flush()
        branch = Branch(organization_id=org.id, name="HQ", code="HQ")
        perms = [Permission(key=key) for key in permission_keys]
        session.add_all([branch, *perms])
        await session.flush()
        session.add_all([RolePermission(role_id=role.id, permission_id=p.id) for p in perms])
        session.add(UserRole(organization_id=org.id, membership_id=membership.id, role_id=role.id))
        await session.commit()
        ids = {"org": org.id, "user": user.id, "branch": branch.id}

    async def override_session():
        async with factory() as session:
            yield session

    async def override_auth():
        async with factory() as session:
            user = await session.get(User, ids["user"])
            return AuthContext(user=user, session=UserSession(id=uuid.uuid4(), user_id=ids["user"], expires_at=datetime.now(UTC)))

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_auth_context] = override_auth
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test"), ids, factory


def _cleanup(client):
    app.dependency_overrides.pop(get_session, None)
    app.dependency_overrides.pop(get_auth_context, None)
    return client.aclose()


@pytest.mark.asyncio
async def test_employee_attendance_leave_and_self_service(postgres_engine):
    client, ids, _factory = await _client(postgres_engine)
    params = {"organization_id": str(ids["org"])}
    try:
        employee = await client.post("/api/v1/hr/employees", params=params, json={
            "branch_id": str(ids["branch"]), "user_id": str(ids["user"]), "first_name": "Taylor",
            "last_name": "Staff", "joining_date": "2026-01-01",
        })
        assert employee.status_code == 201, employee.text
        assert employee.json()["employee_number"].startswith("EMP-")
        assert (await client.get("/api/v1/hr/employees", params=params)).json()["total"] == 1

        attendance = await client.post("/api/v1/hr/attendance", params=params, json={
            "employee_id": employee.json()["id"], "branch_id": str(ids["branch"]), "work_date": "2026-06-01",
            "check_in": "2026-06-01T09:00:00Z", "check_out": "2026-06-01T18:30:00Z",
        })
        assert attendance.status_code == 201, attendance.text
        assert attendance.json()["working_hours"] == "9.50"
        assert attendance.json()["overtime_hours"] == "1.50"

        leave_type = await client.post("/api/v1/hr/leave-types", params=params, json={"code": "ANNUAL", "name": "Annual", "annual_allowance": "10"})
        assert leave_type.status_code == 201, leave_type.text
        leave = await client.post("/api/v1/hr/leave-requests", params=params, json={
            "employee_id": employee.json()["id"], "leave_type_id": leave_type.json()["id"],
            "start_date": "2026-06-15", "end_date": "2026-06-16", "days": "2",
        })
        assert leave.status_code == 201, leave.text
        reviewed = await client.patch(f"/api/v1/hr/leave-requests/{leave.json()['id']}/review", params={**params, "decision": "approved"})
        assert reviewed.status_code == 200 and reviewed.json()["status"] == "approved"

        self_view = await client.get("/api/v1/hr/self", params=params)
        assert self_view.status_code == 200, self_view.text
        assert self_view.json()["employee"]["id"] == employee.json()["id"]
        wrong_tenant = await client.get(f"/api/v1/hr/employees/{employee.json()['id']}", params={"organization_id": str(uuid.uuid4())})
        assert wrong_tenant.status_code == 403
    finally:
        await _cleanup(client)


@pytest.mark.asyncio
async def test_payroll_approval_finalization_accounting_and_duplicate_period(postgres_engine):
    client, ids, factory = await _client(postgres_engine)
    params = {"organization_id": str(ids["org"])}
    try:
        employee = await client.post("/api/v1/hr/employees", params=params, json={"branch_id": str(ids["branch"]), "first_name": "Pay", "last_name": "Roll", "joining_date": "2026-01-01"})
        assert employee.status_code == 201, employee.text
        salary = await client.post("/api/v1/hr/salary-structures", params=params, json={
            "employee_id": employee.json()["id"], "currency": "USD", "basic_salary": "1000.00",
            "allowances": {"housing": "100"}, "deductions": {"configured": "50"}, "effective_from": "2026-01-01",
        })
        assert salary.status_code == 201, salary.text
        async with factory() as session:
            session.add_all([
                Account(organization_id=ids["org"], code="5800", name="Payroll Expense", account_type="expense", normal_balance="debit", system_role="payroll_expense"),
                Account(organization_id=ids["org"], code="2200", name="Salary Payable", account_type="liability", normal_balance="credit", system_role="payroll_payable"),
                Account(organization_id=ids["org"], code="2210", name="Deductions Payable", account_type="liability", normal_balance="credit", system_role="payroll_deductions_payable"),
            ])
            await session.commit()
        run = await client.post("/api/v1/hr/payroll-runs", params=params, json={"period_start": "2026-06-01", "period_end": "2026-06-30"})
        assert run.status_code == 201, run.text
        run_id = run.json()["run"]["id"]
        line = run.json()["items"][0]
        assert line["net"] == "1050.00"
        duplicate = await client.post("/api/v1/hr/payroll-runs", params=params, json={"period_start": "2026-06-01", "period_end": "2026-06-30"})
        assert duplicate.status_code == 409
        approved = await client.patch(f"/api/v1/hr/payroll-runs/{run_id}/approve", params=params)
        assert approved.status_code == 200
        finalized = await client.post(f"/api/v1/hr/payroll-runs/{run_id}/finalize", params=params)
        assert finalized.status_code == 200, finalized.text
        assert finalized.json()["run"]["status"] == "finalized"
        assert finalized.json()["journal_entry"]["status"] == "posted"
        repeated = await client.post(f"/api/v1/hr/payroll-runs/{run_id}/finalize", params=params)
        assert repeated.status_code == 409
    finally:
        await _cleanup(client)
