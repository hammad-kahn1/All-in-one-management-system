"""PostgreSQL integration checks for CRM tenancy and archive behavior."""

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import Membership, Organization, Permission, Role, RolePermission, User, UserRole, UserSession


async def _crm_client(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        organization = Organization(name="CRM Test", slug=f"crm-{uuid.uuid4().hex[:10]}")
        user = User(full_name="CRM Owner", email=f"crm-{uuid.uuid4().hex[:10]}@example.invalid", password_hash="unused", is_active=True, is_verified=True)
        role = Role(organization=organization, name="Business Owner", is_system_role=True)
        membership = Membership(organization=organization, user=user, status="active")
        session.add_all([organization, user, role, membership])
        await session.flush()
        keys = [
            "customers.read", "customers.create", "customers.update", "customers.delete", "customers.import", "customers.export",
            "suppliers.read", "suppliers.create", "suppliers.update", "suppliers.delete", "suppliers.import", "suppliers.export",
        ]
        permissions = [Permission(key=key) for key in keys]
        session.add_all(permissions)
        await session.flush()
        session.add_all([RolePermission(role_id=role.id, permission_id=permission.id) for permission in permissions])
        session.add(UserRole(organization_id=organization.id, membership_id=membership.id, role_id=role.id))
        await session.commit()
        org_id, user_id = organization.id, user.id

    async def override_session():
        async with factory() as session:
            yield session

    async def override_auth():
        async with factory() as session:
            user = await session.get(User, user_id)
            return AuthContext(user=user, session=UserSession(id=uuid.uuid4(), user_id=user_id, expires_at=datetime.now(UTC)))

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_auth_context] = override_auth
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test"), org_id, factory


@pytest.mark.asyncio
async def test_customer_crud_related_records_and_tenant_isolation(postgres_engine):
    client, organization_id, factory = await _crm_client(postgres_engine)
    params = {"organization_id": str(organization_id)}
    try:
        response = await client.post("/api/v1/customers", params=params, json={
            "customer_type": "company", "company_name": "Northwind", "email": "sales@northwind.example",
            "currency": "USD", "credit_limit": "1200.00",
        })
        assert response.status_code == 201, response.text
        customer_id = response.json()["id"]
        assert response.json()["code"].startswith("CUS-")
        invalid = await client.post("/api/v1/customers", params=params, json={"customer_type": "company", "currency": "USD"})
        assert invalid.status_code == 422
        duplicate_email = await client.post("/api/v1/customers", params=params, json={
            "customer_type": "company", "company_name": "Other record", "email": "SALES@NORTHWIND.EXAMPLE", "currency": "USD",
        })
        assert duplicate_email.status_code == 409

        address = await client.post(f"/api/v1/customers/{customer_id}/addresses", params=params, json={
            "address_type": "billing", "street": "1 Main Street", "city": "Springfield", "country": "US", "is_default_billing": True,
        })
        assert address.status_code == 201, address.text
        contact = await client.post(f"/api/v1/customers/{customer_id}/contacts", params=params, json={
            "full_name": "Alex Buyer", "email": "alex@northwind.example", "is_primary": True,
        })
        assert contact.status_code == 201, contact.text
        note = await client.post(f"/api/v1/customers/{customer_id}/notes", params=params, json={"body": "Preferred email contact."})
        assert note.status_code == 201, note.text

        search = await client.get("/api/v1/customers", params={**params, "search": "Northwind", "limit": 1})
        assert search.status_code == 200
        assert search.json()["total"] == 1
        assert len(search.json()["items"]) == 1
        assert len((await client.get(f"/api/v1/customers/{customer_id}/addresses", params=params)).json()) == 1
        assert len((await client.get(f"/api/v1/customers/{customer_id}/contacts", params=params)).json()) == 1
        assert len((await client.get(f"/api/v1/customers/{customer_id}/notes", params=params)).json()) == 1

        updated = await client.put(f"/api/v1/customers/{customer_id}", params=params, json={
            "customer_type": "company", "company_name": "Northwind Trading", "email": "sales@northwind.example", "currency": "USD", "credit_limit": "1500.00",
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["company_name"] == "Northwind Trading"

        archive = await client.delete(f"/api/v1/customers/{customer_id}", params=params)
        assert archive.status_code == 204
        assert (await client.get("/api/v1/customers", params=params)).json()["total"] == 0
        assert (await client.get("/api/v1/customers", params={**params, "include_archived": "true"})).json()["total"] == 1
        restore = await client.post(f"/api/v1/customers/{customer_id}/restore", params=params)
        assert restore.status_code == 204

        other_tenant = await client.get(f"/api/v1/customers/{customer_id}", params={"organization_id": str(uuid.uuid4())})
        assert other_tenant.status_code == 403
        async with factory() as session:
            assert await session.scalar(select(Membership).where(Membership.organization_id == organization_id)) is not None
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)


@pytest.mark.asyncio
async def test_crm_permissions_are_enforced_server_side(postgres_engine):
    client, organization_id, factory = await _crm_client(postgres_engine)
    async with factory() as session:
        owner_role = await session.scalar(select(Role.id).where(Role.organization_id == organization_id))
        create_permission = await session.scalar(select(Permission.id).where(Permission.key == "customers.create"))
        await session.execute(delete(RolePermission).where(RolePermission.role_id == owner_role, RolePermission.permission_id == create_permission))
        await session.commit()
    try:
        denied = await client.post("/api/v1/customers", params={"organization_id": str(organization_id)}, json={
            "customer_type": "company", "company_name": "Unauthorized", "currency": "USD",
        })
        assert denied.status_code == 403
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)


@pytest.mark.asyncio
async def test_supplier_csv_import_export_and_duplicate_email(postgres_engine):
    client, organization_id, _factory = await _crm_client(postgres_engine)
    params = {"organization_id": str(organization_id)}
    try:
        first = await client.post("/api/v1/suppliers", params=params, json={"company_name": "Contoso", "email": "vendor@contoso.example"})
        assert first.status_code == 201, first.text
        duplicate = await client.post("/api/v1/suppliers", params=params, json={"company_name": "Contoso Duplicate", "email": "vendor@contoso.example"})
        assert duplicate.status_code == 409
        supplier_id = first.json()["id"]
        updated = await client.put(f"/api/v1/suppliers/{supplier_id}", params=params, json={"company_name": "Contoso Trading", "email": "vendor@contoso.example", "currency": "USD"})
        assert updated.status_code == 200, updated.text
        supplier_address = await client.post(f"/api/v1/suppliers/{supplier_id}/addresses", params=params, json={"address_type": "shipping", "street": "2 Market Road", "city": "Metro", "country": "PK"})
        assert supplier_address.status_code == 201, supplier_address.text
        supplier_contact = await client.post(f"/api/v1/suppliers/{supplier_id}/contacts", params=params, json={"full_name": "Sam Vendor", "is_primary": True})
        assert supplier_contact.status_code == 201, supplier_contact.text

        content = b"company_name,email,currency\nFabrikam,vendor@fabrikam.example,USD\n"
        imported = await client.post("/api/v1/suppliers/import", params=params, files={"file": ("suppliers.csv", content, "text/csv")})
        assert imported.status_code == 200, imported.text
        assert imported.json()["imported"] == 1
        exported = await client.get("/api/v1/suppliers/export", params={**params, "format": "csv"})
        assert exported.status_code == 200
        assert "Fabrikam" in exported.text
        excel = await client.get("/api/v1/suppliers/export", params={**params, "format": "xlsx"})
        assert excel.status_code == 200
        assert excel.content.startswith(b"PK")
        archived = await client.delete(f"/api/v1/suppliers/{supplier_id}", params=params)
        assert archived.status_code == 204
        restored = await client.post(f"/api/v1/suppliers/{supplier_id}/restore", params=params)
        assert restored.status_code == 204
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)
