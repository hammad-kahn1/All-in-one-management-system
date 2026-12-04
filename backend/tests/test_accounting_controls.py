"""PostgreSQL integration checks for accounting controls, reporting, and reconciliation."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import (
    Customer, Invoice, Membership, Organization, Permission, Role, RolePermission,
    Supplier, SupplierBill, User, UserRole, UserSession,
)


async def _ctx(engine, perms):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        org = Organization(name="Controls Co", slug=f"control-{uuid.uuid4().hex[:10]}")
        user = User(
            full_name="Controller", email=f"ctrl-{uuid.uuid4().hex[:8]}@example.invalid",
            password_hash="x", is_active=True, is_verified=True,
        )
        role = Role(organization=org, name="Controller", is_system_role=True)
        membership = Membership(organization=org, user=user, status="active")
        session.add_all([org, user, role, membership])
        await session.flush()
        existing = {
            row.key: row for row in (
                await session.scalars(select(Permission).where(Permission.key.in_(perms)))
            ).all()
        }
        permission_rows = []
        for key in perms:
            permission = existing.get(key)
            if permission is None:
                permission = Permission(key=key)
                session.add(permission)
                await session.flush()
                existing[key] = permission
            permission_rows.append(permission)
        session.add_all([RolePermission(role_id=role.id, permission_id=p.id) for p in permission_rows])
        session.add(UserRole(organization_id=org.id, membership_id=membership.id, role_id=role.id))
        await session.commit()
        ids = {"org": org.id, "user": user.id}

    async def override_session():
        async with factory() as session:
            yield session

    async def override_auth():
        async with factory() as session:
            user = await session.get(User, ids["user"])
            return AuthContext(user=user, session=UserSession(
                id=uuid.uuid4(), user_id=ids["user"], expires_at=datetime.now(UTC)
            ))

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_auth_context] = override_auth
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, ids, factory


def _cleanup(client):
    app.dependency_overrides.pop(get_session, None)
    app.dependency_overrides.pop(get_auth_context, None)
    return client.aclose()


PERMS = [
    "accounting.read", "accounting.post", "accounting.manage",
    "accounting.periods.manage", "accounting.periods.reopen", "accounting.tax.manage",
    "accounting.receivables.manage", "accounting.payables.manage",
    "accounting.bank.manage", "accounting.bank.reconcile",
]


async def _accounts(client, params):
    response = await client.get("/api/v1/accounting/accounts", params=params)
    assert response.status_code == 200, response.text
    return {row["code"]: row["id"] for row in response.json()["items"]}


@pytest.mark.asyncio
async def test_financial_periods_and_tax_configuration(postgres_engine):
    client, ids, _factory = await _ctx(postgres_engine, PERMS)
    params = {"organization_id": str(ids["org"])}
    today = date.today()
    year_start = date(today.year, 1, 1)
    year_end = date(today.year, 12, 31)
    try:
        setup = await client.post("/api/v1/accounting/setup/defaults", params=params)
        assert setup.status_code == 200, setup.text
        accounts = await _accounts(client, params)

        year = await client.post("/api/v1/accounting/financial-years", params=params, json={
            "name": f"FY {today.year}", "start_date": str(year_start), "end_date": str(year_end),
        })
        assert year.status_code == 201, year.text
        year_id = year.json()["id"]

        period = await client.post("/api/v1/accounting/periods", params=params, json={
            "financial_year_id": year_id, "name": f"FY {today.year}",
            "start_date": str(year_start), "end_date": str(year_end),
        })
        assert period.status_code == 201, period.text
        period_id = period.json()["id"]

        overlap = await client.post("/api/v1/accounting/periods", params=params, json={
            "financial_year_id": year_id, "name": "Overlapping",
            "start_date": str(today), "end_date": str(today),
        })
        assert overlap.status_code == 409

        draft = await client.post("/api/v1/accounting/journal-entries", params=params, json={
            "entry_date": str(today), "description": "Open period entry",
            "lines": [
                {"account_id": accounts["1130"], "debit": "50.00", "credit": "0"},
                {"account_id": accounts["4100"], "debit": "0", "credit": "50.00"},
            ],
        })
        assert draft.status_code == 201, draft.text
        entry_id = draft.json()["entry"]["id"]
        posted = await client.post(f"/api/v1/accounting/journal-entries/{entry_id}/post", params=params)
        assert posted.status_code == 200, posted.text

        closed = await client.post(f"/api/v1/accounting/periods/{period_id}/close", params=params)
        assert closed.status_code == 200, closed.text
        assert closed.json()["status"] == "closed"

        blocked = await client.post("/api/v1/accounting/journal-entries", params=params, json={
            "entry_date": str(today), "description": "Closed period entry", "post_immediately": True,
            "lines": [
                {"account_id": accounts["1130"], "debit": "10.00", "credit": "0"},
                {"account_id": accounts["4100"], "debit": "0", "credit": "10.00"},
            ],
        })
        assert blocked.status_code == 409

        reopened = await client.post(f"/api/v1/accounting/periods/{period_id}/reopen", params=params)
        assert reopened.status_code == 200, reopened.text
        assert reopened.json()["status"] == "open"

        category = await client.post("/api/v1/accounting/tax-categories", params=params, json={
            "code": "VAT", "name": "Value added tax",
        })
        assert category.status_code == 201, category.text
        category_id = category.json()["id"]

        rate = await client.post("/api/v1/accounting/tax-rates", params=params, json={
            "code": "VAT15", "name": "VAT 15%", "rate": "15.00", "tax_category_id": category_id,
            "jurisdiction": "Local",
        })
        assert rate.status_code == 201, rate.text
        rate_id = rate.json()["id"]

        invalid = await client.post("/api/v1/accounting/tax-rates", params=params, json={
            "code": "BAD", "name": "Bad rate", "rate": "101",
        })
        assert invalid.status_code == 422

        updated = await client.put(f"/api/v1/accounting/tax-rates/{rate_id}", params=params, json={
            "rate": "16.00", "is_inclusive_default": True,
        })
        assert updated.status_code == 200, updated.text
        assert float(updated.json()["rate"]) == 16.0

        summary = await client.get("/api/v1/accounting/reports/tax-summary", params=params)
        assert summary.status_code == 200, summary.text
        assert "net_tax" in summary.json()
    finally:
        await _cleanup(client)


@pytest.mark.asyncio
async def test_bank_reconciliation_cash_transactions_and_reports(postgres_engine):
    client, ids, _factory = await _ctx(postgres_engine, PERMS)
    params = {"organization_id": str(ids["org"])}
    today = date.today()
    try:
        await client.post("/api/v1/accounting/setup/defaults", params=params)
        accounts = await _accounts(client, params)

        bank = await client.post("/api/v1/accounting/bank-accounts", params=params, json={
            "name": "Operating account", "account_id": accounts["1120"], "bank_name": "First Bank",
        })
        assert bank.status_code == 201, bank.text
        bank_id = bank.json()["id"]

        deposit = await client.post("/api/v1/accounting/journal-entries", params=params, json={
            "entry_date": str(today), "description": "Customer deposit", "post_immediately": True,
            "lines": [
                {"account_id": accounts["1120"], "debit": "100.00", "credit": "0"},
                {"account_id": accounts["4100"], "debit": "0", "credit": "100.00"},
            ],
        })
        assert deposit.status_code == 201, deposit.text
        entry_id = deposit.json()["entry"]["id"]

        line = await client.post("/api/v1/accounting/bank-statement-lines", params=params, json={
            "bank_account_id": bank_id, "statement_date": str(today),
            "description": "Deposit", "amount": "100.00", "external_id": "stmt-1",
        })
        assert line.status_code == 201, line.text
        line_id = line.json()["id"]

        candidates = await client.get(
            f"/api/v1/accounting/bank-statement-lines/{line_id}/candidates", params=params
        )
        assert candidates.status_code == 200, candidates.text
        assert entry_id in {row["entry_id"] for row in candidates.json()["items"]}

        matched = await client.post("/api/v1/accounting/bank-reconciliation/match", params=params, json={
            "statement_line_id": line_id, "journal_entry_id": entry_id,
        })
        assert matched.status_code == 200, matched.text
        assert matched.json()["status"] == "reconciled"

        duplicate = await client.post("/api/v1/accounting/bank-reconciliation/match", params=params, json={
            "statement_line_id": line_id, "journal_entry_id": entry_id,
        })
        assert duplicate.status_code == 409

        unmatched = await client.post(
            f"/api/v1/accounting/bank-reconciliation/unmatch/{line_id}", params=params
        )
        assert unmatched.status_code == 200, unmatched.text
        assert unmatched.json()["status"] == "unreconciled"

        receipt = await client.post("/api/v1/accounting/cash/receipts", params=params, json={
            "account_id": accounts["1110"], "counter_account_id": accounts["4100"], "amount": "25.00",
        })
        assert receipt.status_code == 201, receipt.text
        assert receipt.json()["entry"]["journal_type"] == "cash_receipt"

        summary = await client.get("/api/v1/accounting/reports/cash-bank", params=params)
        assert summary.status_code == 200, summary.text
        cash_flow = await client.get("/api/v1/accounting/reports/cash-flow", params=params)
        assert cash_flow.status_code == 200, cash_flow.text
        journal = await client.get("/api/v1/accounting/reports/journal", params=params)
        assert journal.status_code == 200, journal.text
        assert journal.json()["total"] >= 2
    finally:
        await _cleanup(client)


@pytest.mark.asyncio
async def test_aging_statements_csv_and_control_permissions(postgres_engine):
    client, ids, factory = await _ctx(postgres_engine, PERMS)
    params = {"organization_id": str(ids["org"])}
    today = date.today()
    try:
        async with factory() as session:
            customer = Customer(
                organization_id=ids["org"], code="C-AGE", customer_type="company",
                company_name="Aged Customer", currency="USD",
            )
            supplier = Supplier(
                organization_id=ids["org"], code="S-AGE", company_name="Aged Supplier", currency="USD",
            )
            session.add_all([customer, supplier])
            await session.flush()
            invoice = Invoice(
                organization_id=ids["org"], customer_id=customer.id, number="INV-AGE-1",
                idempotency_key="inv-age-1", status="issued",
                issue_date=today - timedelta(days=40), due_date=today - timedelta(days=35),
                currency="USD", subtotal=Decimal("100"), discount_total=Decimal("0"),
                tax_total=Decimal("0"), grand_total=Decimal("100"),
                customer_name_snapshot="Aged Customer", organization_name_snapshot="Controls Co",
                created_by=ids["user"],
            )
            bill = SupplierBill(
                organization_id=ids["org"], supplier_id=supplier.id, number="BILL-AGE-1",
                idempotency_key="bill-age-1", supplier_invoice_number="SUP-AGE-1",
                supplier_invoice_date=today - timedelta(days=40),
                due_date=today - timedelta(days=35), currency="USD", status="posted",
                subtotal=Decimal("200"), discount_total=Decimal("0"), tax_total=Decimal("0"),
                additional_charges=Decimal("0"), grand_total=Decimal("200"),
                paid_amount=Decimal("0"), created_by=ids["user"],
            )
            session.add_all([invoice, bill])
            await session.commit()
            customer_id, supplier_id = customer.id, supplier.id

        ar = await client.get("/api/v1/accounting/receivables/aging", params=params)
        assert ar.status_code == 200, ar.text
        assert float(ar.json()["total_outstanding"]) == 100.0
        assert ar.json()["rows"][0]["bucket"] == "31-60"

        ar_csv = await client.get(
            "/api/v1/accounting/receivables/aging", params={**params, "format": "csv"}
        )
        assert ar_csv.status_code == 200, ar_csv.text
        assert "Customer" in ar_csv.text

        ap = await client.get("/api/v1/accounting/payables/aging", params=params)
        assert ap.status_code == 200, ap.text
        assert float(ap.json()["total_outstanding"]) == 200.0

        customer_statement = await client.get(
            f"/api/v1/accounting/receivables/customers/{customer_id}/statement", params=params
        )
        assert customer_statement.status_code == 200, customer_statement.text
        assert float(customer_statement.json()["closing_balance"]) == 100.0

        supplier_statement = await client.get(
            f"/api/v1/accounting/payables/suppliers/{supplier_id}/statement", params=params
        )
        assert supplier_statement.status_code == 200, supplier_statement.text
        assert float(supplier_statement.json()["closing_balance"]) == 200.0
    finally:
        await _cleanup(client)

    read_only, read_ids, _ = await _ctx(postgres_engine, ["accounting.read"])
    read_params = {"organization_id": str(read_ids["org"])}
    try:
        denied_year = await read_only.post("/api/v1/accounting/financial-years", params=read_params, json={
            "name": "FY Denied", "start_date": str(date(today.year, 1, 1)),
            "end_date": str(date(today.year, 12, 31)),
        })
        assert denied_year.status_code == 403
        denied_tax = await read_only.post("/api/v1/accounting/tax-categories", params=read_params, json={
            "code": "DENIED", "name": "Denied",
        })
        assert denied_tax.status_code == 403
        denied_ar = await read_only.get("/api/v1/accounting/receivables/aging", params=read_params)
        assert denied_ar.status_code == 403
        allowed_books = await read_only.get("/api/v1/accounting/trial-balance", params=read_params)
        assert allowed_books.status_code == 200
    finally:
        await _cleanup(read_only)
