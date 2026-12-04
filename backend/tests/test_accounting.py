"""PostgreSQL integration checks for the accounting module and RBAC."""

import uuid
from datetime import UTC, date, datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import (
    Membership, Organization, Permission, Role, RolePermission, User, UserRole, UserSession,
)


async def _ctx(engine, perms):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        org = Organization(name="Ledger Co", slug=f"acct-{uuid.uuid4().hex[:10]}")
        user = User(
            full_name="Accountant", email=f"acct-{uuid.uuid4().hex[:8]}@example.invalid",
            password_hash="x", is_active=True, is_verified=True,
        )
        role = Role(organization=org, name="Accountant", is_system_role=True)
        membership = Membership(organization=org, user=user, status="active")
        session.add_all([org, user, role, membership])
        await session.flush()
        perm_rows = [Permission(key=key) for key in perms]
        session.add_all(perm_rows)
        await session.flush()
        session.add_all([RolePermission(role_id=role.id, permission_id=p.id) for p in perm_rows])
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
    return client, ids


def _cleanup(client):
    app.dependency_overrides.pop(get_session, None)
    app.dependency_overrides.pop(get_auth_context, None)
    return client.aclose()


@pytest.mark.asyncio
async def test_chart_of_accounts_setup_crud_and_tree(postgres_engine):
    client, ids = await _ctx(postgres_engine, ["accounting.read", "accounting.post", "accounting.manage"])
    params = {"organization_id": str(ids["org"])}
    try:
        setup = await client.post("/api/v1/accounting/setup/defaults", params=params)
        assert setup.status_code == 200, setup.text
        assert setup.json()["accounts_created"] > 0

        accounts = await client.get("/api/v1/accounting/accounts", params={**params, "search": "Receivable"})
        assert accounts.status_code == 200, accounts.text
        codes = {row["code"] for row in accounts.json()["items"]}
        assert "1130" in codes

        tree = await client.get("/api/v1/accounting/accounts/tree", params=params)
        assert tree.status_code == 200, tree.text
        assert tree.json()["total"] >= setup.json()["accounts_created"]

        category = await client.post("/api/v1/accounting/account-categories", params=params, json={
            "code": "610", "name": "Operating Expenses",
        })
        assert category.status_code == 201, category.text
        parent = await client.get("/api/v1/accounting/accounts", params={**params, "search": "5300"})
        parent_id = parent.json()["items"][0]["id"]

        created = await client.post("/api/v1/accounting/accounts", params=params, json={
            "code": "5310", "name": "Office Supplies", "account_type": "expense",
            "parent_id": parent_id, "category_id": category.json()["id"],
            "opening_balance": "0", "normal_balance": "debit",
        })
        assert created.status_code == 201, created.text
        account = created.json()
        assert account["normal_balance"] == "debit"

        updated = await client.put(f"/api/v1/accounting/accounts/{account['id']}", params=params, json={
            "name": "Office & Supplies",
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "Office & Supplies"

        system = await client.get("/api/v1/accounting/accounts", params={**params, "search": "1130"})
        system_id = system.json()["items"][0]["id"]
        denied = await client.delete(f"/api/v1/accounting/accounts/{system_id}", params=params)
        assert denied.status_code == 409

        removed = await client.delete(f"/api/v1/accounting/accounts/{account['id']}", params=params)
        assert removed.status_code == 200, removed.text
    finally:
        await _cleanup(client)


@pytest.mark.asyncio
async def test_journal_posting_trial_balance_reports_and_reversal(postgres_engine):
    client, ids = await _ctx(postgres_engine, ["accounting.read", "accounting.post", "accounting.manage"])
    params = {"organization_id": str(ids["org"])}
    try:
        await client.post("/api/v1/accounting/setup/defaults", params=params)
        accounts = (await client.get("/api/v1/accounting/accounts", params=params)).json()["items"]
        by_code = {row["code"]: row["id"] for row in accounts}
        receivable = by_code["1130"]
        revenue = by_code["4100"]

        unbalanced = await client.post("/api/v1/accounting/journal-entries", params=params, json={
            "entry_date": str(date.today()),
            "description": "Unbalanced entry",
            "lines": [
                {"account_id": receivable, "debit": "100.00", "credit": "0"},
                {"account_id": revenue, "debit": "0", "credit": "90.00"},
            ],
        })
        assert unbalanced.status_code == 422

        draft = await client.post("/api/v1/accounting/journal-entries", params=params, json={
            "entry_date": str(date.today()),
            "description": "Customer sale on credit",
            "reference": "MANUAL-1",
            "lines": [
                {"account_id": receivable, "debit": "250.00", "credit": "0"},
                {"account_id": revenue, "debit": "0", "credit": "250.00"},
            ],
        })
        assert draft.status_code == 201, draft.text
        entry_id = draft.json()["entry"]["id"]
        assert draft.json()["entry"]["status"] == "draft"

        posted = await client.post(f"/api/v1/accounting/journal-entries/{entry_id}/post", params=params)
        assert posted.status_code == 200, posted.text

        trial = (await client.get("/api/v1/accounting/trial-balance", params=params)).json()
        assert trial["balanced"] is True
        assert float(trial["total_debit"]) == float(trial["total_credit"])
        receivable_row = next(row for row in trial["rows"] if row["code"] == "1130")
        assert float(receivable_row["debit"]) == 250.0

        pnl = (await client.get("/api/v1/accounting/reports/profit-loss", params=params)).json()
        assert float(pnl["total_revenue"]) == 250.0
        assert float(pnl["net_profit"]) == 250.0

        balance = (await client.get("/api/v1/accounting/reports/balance-sheet", params=params)).json()
        assert balance["balanced"] is True
        assert float(balance["total_assets"]) == 250.0
        assert float(balance["total_equity"]) == 250.0

        ledger = (await client.get("/api/v1/accounting/ledger", params={**params, "account_id": receivable})).json()
        assert float(ledger["closing_balance"]) == 250.0

        reversal = await client.post(f"/api/v1/accounting/journal-entries/{entry_id}/reverse", params=params)
        assert reversal.status_code == 200, reversal.text
        assert reversal.json()["entry"]["journal_type"] == "reversal"

        pnl_after = (await client.get("/api/v1/accounting/reports/profit-loss", params=params)).json()
        assert float(pnl_after["net_profit"]) == 0.0
        trial_after = (await client.get("/api/v1/accounting/trial-balance", params=params)).json()
        assert trial_after["balanced"] is True
    finally:
        await _cleanup(client)


@pytest.mark.asyncio
async def test_accounting_permissions_and_tenant_isolation(postgres_engine):
    read_only, ids = await _ctx(postgres_engine, ["accounting.read"])
    params = {"organization_id": str(ids["org"])}
    try:
        denied = await read_only.post("/api/v1/accounting/accounts", params=params, json={
            "code": "9000", "name": "Restricted", "account_type": "asset",
        })
        assert denied.status_code == 403
    finally:
        await _cleanup(read_only)

    owner, owner_ids = await _ctx(postgres_engine, ["accounting.read", "accounting.manage"])
    owner_params = {"organization_id": str(owner_ids["org"])}
    try:
        created = await owner.post("/api/v1/accounting/accounts", params=owner_params, json={
            "code": "9000", "name": "Tenant Only", "account_type": "asset",
        })
        assert created.status_code == 201, created.text
        other = await owner.get("/api/v1/accounting/accounts", params={**owner_params, "search": "9000"})
        assert other.json()["total"] == 1
        not_found = await owner.get(
            f"/api/v1/accounting/accounts/{created.json()['id']}",
            params={"organization_id": str(ids["org"])},
        )
        assert not_found.status_code in {403, 404}
    finally:
        await _cleanup(owner)
