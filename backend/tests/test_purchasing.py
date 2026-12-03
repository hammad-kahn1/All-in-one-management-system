"""PostgreSQL integration checks for purchasing core flows and RBAC."""

import uuid
from datetime import UTC, datetime, date

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import (
    Membership, Organization, Permission, Role, RolePermission, User, UserRole, UserSession,
    Supplier, Warehouse, UnitOfMeasure, Product, StockBalance,
)


async def _ctx(engine, perms):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        org = Organization(name="Purch", slug=f"p-{uuid.uuid4().hex[:10]}")
        user = User(full_name="Buyer", email=f"b-{uuid.uuid4().hex[:8]}@example.invalid", password_hash="x", is_active=True, is_verified=True)
        role = Role(organization=org, name="Owner", is_system_role=True)
        membership = Membership(organization=org, user=user, status="active")
        session.add_all([org, user, role, membership])
        await session.flush()
        perm_rows = [Permission(key=k) for k in perms]
        session.add_all(perm_rows)
        await session.flush()
        session.add_all([RolePermission(role_id=role.id, permission_id=p.id) for p in perm_rows])
        session.add(UserRole(organization_id=org.id, membership_id=membership.id, role_id=role.id))
        supplier = Supplier(organization_id=org.id, code="SUP-001", company_name="Acme", status="active", currency="USD")
        wh = Warehouse(organization_id=org.id, code="WH1", name="Main", is_active=True)
        unit = UnitOfMeasure(organization_id=org.id, code="EA", name="Each", dimension="count", factor_to_base=1, is_base_unit=True, status="active")
        session.add_all([supplier, wh, unit])
        await session.flush()
        product = Product(organization_id=org.id, sku="SKU-1", name="Widget", unit_id=unit.id, product_type="simple", purchase_price=10, selling_price=20, tax_rate=0, minimum_stock=0, reorder_level=0, reorder_quantity=0, status="active")
        session.add(product)
        await session.commit()
        ids = {"org": org.id, "user": user.id, "supplier": supplier.id, "wh": wh.id, "unit": unit.id, "product": product.id}

    async def override_session():
        async with factory() as session:
            yield session

    async def override_auth():
        async with factory() as session:
            user = await session.get(User, ids["user"])
            return AuthContext(user=user, session=UserSession(id=uuid.uuid4(), user_id=ids["user"], expires_at=datetime.now(UTC)))

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_auth_context] = override_auth
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, ids, factory


@pytest.mark.asyncio
async def test_purchase_order_receipt_bill_payment_and_return(postgres_engine):
    perms = ["purchases.read","purchases.create","purchases.approve","purchases.receive","purchases.pay","purchases.return","purchases.reports.read","products.read","inventory.read","suppliers.read","warehouses.read"]
    client, ids, factory = await _ctx(postgres_engine, perms)
    p = {"organization_id": str(ids["org"])}
    try:
        po = await client.post("/api/v1/purchase-orders", params=p, json={
            "supplier_id": str(ids["supplier"]), "warehouse_id": str(ids["wh"]), "idempotency_key": "po-1-00000001",
            "items": [{"product_id": str(ids["product"]), "quantity": "5", "unit_price": "10.00", "discount_type": "none", "discount_value": "0", "tax_rate": "0"}],
        })
        assert po.status_code == 201, po.text
        po_id = po.json()["purchase_order"]["id"]
        await client.post(f"/api/v1/purchase-orders/{po_id}/submit", params=p)
        await client.post(f"/api/v1/purchase-orders/{po_id}/approve", params=p)
        detail = await client.get(f"/api/v1/purchase-orders/{po_id}", params=p)
        po_item_id = detail.json()["items"][0]["id"]

        rec = await client.post(f"/api/v1/purchase-orders/{po_id}/receipts", params=p, json={
            "idempotency_key": "grn-1-00000001",
            "items": [{"purchase_order_item_id": po_item_id, "received_quantity": "3", "rejected_quantity": "0", "damaged_quantity": "0", "missing_quantity": "0"}],
        })
        assert rec.status_code == 201, rec.text

        async with factory() as session:
            bal = await session.scalar(select(StockBalance).where(StockBalance.organization_id == ids["org"], StockBalance.product_id == ids["product"]))
            assert bal is not None and float(bal.on_hand) == 3.0

        bill = await client.post("/api/v1/supplier-bills", params=p, json={
            "purchase_order_id": po_id, "supplier_invoice_number": "INV-1", "supplier_invoice_date": str(date.today()),
            "idempotency_key": "bill-1-00000001",
        })
        assert bill.status_code == 201, bill.text
        bill_id = bill.json()["bill"]["id"]
        posted = await client.post(f"/api/v1/supplier-bills/{bill_id}/post", params=p, json={"confirm_duplicate": False})
        assert posted.status_code == 200, posted.text

        pay = await client.post("/api/v1/supplier-payments", params=p, json={
            "supplier_id": str(ids["supplier"]), "amount": "30.00", "payment_method": "bank_transfer", "idempotency_key": "pay-1-00000001",
            "allocations": [{"supplier_bill_id": bill_id, "amount": "30.00"}],
        })
        assert pay.status_code == 201, pay.text

        pret = await client.post("/api/v1/purchase-returns", params=p, json={
            "purchase_order_id": po_id, "idempotency_key": "pret-1-00000001",
            "items": [{"purchase_order_item_id": po_item_id, "quantity": "1"}],
        })
        assert pret.status_code == 201, pret.text
        async with factory() as session:
            bal = await session.scalar(select(StockBalance).where(StockBalance.organization_id == ids["org"], StockBalance.product_id == ids["product"]))
            assert float(bal.on_hand) == 2.0
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)


@pytest.mark.asyncio
async def test_purchase_permissions_enforced(postgres_engine):
    client, ids, _ = await _ctx(postgres_engine, ["purchases.read"])  # no create
    p = {"organization_id": str(ids["org"])}
    try:
        r = await client.post("/api/v1/purchase-orders", params=p, json={
            "supplier_id": str(ids["supplier"]), "warehouse_id": str(ids["wh"]), "idempotency_key": "po-deny-0001",
            "items": [{"product_id": str(ids["product"]), "quantity": "1", "unit_price": "1"}],
        })
        assert r.status_code == 403
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)
