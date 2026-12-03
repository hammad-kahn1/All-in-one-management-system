"""PostgreSQL-backed inventory invariants and tenant security checks."""

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import (
    Membership, Organization, Permission, Product, Role, RolePermission, StockBalance,
    StockMovement, UnitOfMeasure, User, UserRole, UserSession, Warehouse,
)


async def _inventory_client(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        org = Organization(name="Inventory Test", slug=f"stock-{uuid.uuid4().hex[:10]}")
        user = User(full_name="Stock Owner", email=f"stock-{uuid.uuid4().hex[:10]}@example.invalid", password_hash="unused", is_active=True, is_verified=True)
        role = Role(organization=org, name="Business Owner", is_system_role=True)
        membership = Membership(organization=org, user=user, status="active")
        session.add_all([org, user, role, membership]); await session.flush()
        permissions = [Permission(key=k) for k in ("products.read", "products.create", "inventory.read", "inventory.receive", "inventory.issue", "warehouses.read", "warehouses.create")]
        session.add_all(permissions); await session.flush()
        session.add_all([RolePermission(role_id=role.id, permission_id=p.id) for p in permissions])
        session.add(UserRole(organization_id=org.id, membership_id=membership.id, role_id=role.id))
        await session.commit()
        org_id, user_id = org.id, user.id

    async def override_session():
        async with factory() as session:
            yield session

    async def override_auth():
        async with factory() as session:
            user = await session.get(User, user_id)
            return AuthContext(user=user, session=UserSession(id=uuid.uuid4(), user_id=user_id, expires_at=datetime.now(UTC)))

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_auth_context] = override_auth
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test"), org_id, user_id, factory


@pytest.mark.asyncio
async def test_product_receipt_issue_idempotency_and_ledger_reconcile(postgres_engine):
    client, organization_id, user_id, factory = await _inventory_client(postgres_engine)
    params = {"organization_id": str(organization_id)}
    try:
        async with factory() as session:
            unit = UnitOfMeasure(organization_id=organization_id, code="EA", name="Each", dimension="count", factor_to_base=1, is_base_unit=True)
            warehouse = Warehouse(organization_id=organization_id, code="MAIN", name="Main warehouse")
            session.add_all([unit, warehouse]); await session.commit()
            unit_id, warehouse_id = unit.id, warehouse.id
        product_resp = await client.post("/api/v1/products", params=params, json={"name": "Widget", "unit_id": str(unit_id), "purchase_price": "5.25"})
        assert product_resp.status_code == 201, product_resp.text
        product_id = product_resp.json()["id"]
        receipt = {"idempotency_key": "widget-receipt-0001", "lines": [{"warehouse_id": str(warehouse_id), "product_id": product_id, "unit_id": str(unit_id), "quantity": "10", "unit_cost": "5.25"}]}
        assert (await client.post("/api/v1/inventory/receipts", params=params, json=receipt)).status_code == 201
        assert (await client.post("/api/v1/inventory/receipts", params=params, json=receipt)).status_code == 201
        receipt_two = {"idempotency_key": "widget-receipt-0002", "lines": [{"warehouse_id": str(warehouse_id), "product_id": product_id, "unit_id": str(unit_id), "quantity": "10", "unit_cost": "10.00"}]}
        assert (await client.post("/api/v1/inventory/receipts", params=params, json=receipt_two)).status_code == 201
        issue = {"idempotency_key": "widget-issue-0001", "lines": [{"warehouse_id": str(warehouse_id), "product_id": product_id, "unit_id": str(unit_id), "quantity": "3"}]}
        assert (await client.post("/api/v1/inventory/issues", params=params, json=issue)).status_code == 201
        too_much = {"idempotency_key": "widget-issue-0002", "lines": [{"warehouse_id": str(warehouse_id), "product_id": product_id, "unit_id": str(unit_id), "quantity": "99"}]}
        assert (await client.post("/api/v1/inventory/issues", params=params, json=too_much)).status_code == 409
        async with factory() as session:
            balance = await session.scalar(select(StockBalance).where(StockBalance.organization_id == organization_id, StockBalance.product_id == uuid.UUID(product_id)))
            movements = list((await session.scalars(select(StockMovement).where(StockMovement.organization_id == organization_id, StockMovement.product_id == uuid.UUID(product_id)))).all())
            assert balance.on_hand == 17
            assert balance.average_cost == pytest.approx(7.625)
            assert sum((movement.stock_delta for movement in movements), start=0) == balance.on_hand
            assert len(movements) == 3
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_inventory_requests_are_tenant_and_permission_scoped(postgres_engine):
    client, organization_id, _user_id, _factory = await _inventory_client(postgres_engine)
    try:
        unknown_organization = uuid.uuid4()
        denied_tenant = await client.get("/api/v1/products", params={"organization_id": str(unknown_organization)})
        assert denied_tenant.status_code == 403
        denied_permission = await client.post("/api/v1/inventory/adjustments", params={"organization_id": str(organization_id)}, json={
            "warehouse_id": str(uuid.uuid4()), "reason": "test", "idempotency_key": "adjust-denied-0001",
            "lines": [{"product_id": str(uuid.uuid4()), "unit_id": str(uuid.uuid4()), "counted_quantity": "1"}],
        })
        assert denied_permission.status_code == 403
    finally:
        await client.aclose()
        app.dependency_overrides.clear()
