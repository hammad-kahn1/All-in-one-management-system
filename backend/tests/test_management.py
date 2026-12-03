"""PostgreSQL-backed tests for tenant admin endpoints."""

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api import management
from app.auth.dependencies import AuthContext, get_auth_context
from app.core.database import get_session
from app.main import app
from app.models import (
    Branch,
    EmailVerificationToken,
    AuditLog,
    Membership,
    Organization,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
)


async def _owner_fixture(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        organization = Organization(name="Admin Test", slug=f"admin-{uuid.uuid4().hex[:8]}")
        user = User(
            full_name="Admin Owner",
            email=f"owner-{uuid.uuid4().hex[:8]}@example.invalid",
            password_hash="argon2 test hash not used by these routes",
            is_active=True,
            is_verified=True,
        )
        role = Role(organization=organization, name="Business Owner", is_system_role=True)
        branch = Branch(organization=organization, name="Central", code="CTR")
        membership = Membership(organization=organization, user=user, status="active")
        session.add_all([organization, user, role, branch, membership])
        await session.flush()
        keys = [
            "dashboard.read", "users.read", "users.create", "users.update",
            "users.delete", "settings.manage",
        ]
        permission_models = [Permission(key=key) for key in keys]
        session.add_all(permission_models)
        await session.flush()
        session.add_all([
            RolePermission(role_id=role.id, permission_id=permission.id)
            for permission in permission_models
        ])
        session.add(UserRole(
            organization_id=organization.id,
            membership_id=membership.id,
            role_id=role.id,
        ))
        await session.commit()
        return factory, organization.id, user.id, membership.id, branch.id, role.id


async def _client(factory, user_id):
    async def override_session():
        async with factory() as session:
            yield session

    async def override_auth():
        async with factory() as session:
            user = await session.get(User, user_id)
            return AuthContext(
                user=user,
                session=UserSession(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    expires_at=datetime.now(UTC),
                ),
            )

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_auth_context] = override_auth
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )
    return client


@pytest.mark.asyncio
async def test_dashboard_and_member_data_are_tenant_scoped_and_redacted(postgres_engine):
    factory, org_id, user_id, membership_id, _branch_id, _role_id = await _owner_fixture(postgres_engine)
    client = await _client(factory, user_id)
    try:
        dashboard = await client.get(f"/api/v1/organizations/{org_id}/dashboard/overview")
        assert dashboard.status_code == 200
        metrics = dashboard.json()["metrics"]
        assert metrics["revenue"]["value"] is None
        assert metrics["expenses"]["value"] is None
        assert metrics["net_profit"]["value"] is None
        assert metrics["members"]["value"] == 1

        members = await client.get(f"/api/v1/organizations/{org_id}/users")
        assert members.status_code == 200
        assert members.json()["items"][0]["membership_id"] == str(membership_id)
        assert "password_hash" not in members.text
        assert "refresh_token" not in members.text

        foreign_org = uuid.uuid4()
        forbidden = await client.get(f"/api/v1/organizations/{foreign_org}/users")
        assert forbidden.status_code == 403
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)


@pytest.mark.asyncio
async def test_system_roles_are_protected_and_invites_are_audited(postgres_engine, monkeypatch):
    factory, org_id, user_id, _membership_id, branch_id, role_id = await _owner_fixture(postgres_engine)
    sent: list[tuple[str, str, str]] = []

    async def capture_invite(email: str, token: str, org_name: str) -> None:
        sent.append((email, token, org_name))

    monkeypatch.setattr(management, "send_invitation_email", capture_invite)
    client = await _client(factory, user_id)
    try:
        protected = await client.patch(
            f"/api/v1/organizations/{org_id}/roles/{role_id}",
            json={"name": "Changed Owner"},
        )
        assert protected.status_code == 409

        role_response = await client.post(
            f"/api/v1/organizations/{org_id}/roles",
            json={"name": "Branch Viewer", "description": "Read-only dashboard", "permission_keys": ["dashboard.read"]},
        )
        assert role_response.status_code == 201
        new_role_id = role_response.json()["id"]

        invited = await client.post(
            f"/api/v1/organizations/{org_id}/users",
            json={
                "full_name": "Invited Member",
                "email": "invited@example.invalid",
                "assignments": [{"role_id": new_role_id, "branch_id": str(branch_id)}],
            },
        )
        assert invited.status_code == 201
        assert "password_hash" not in invited.text
        assert sent and sent[0][0] == "invited@example.invalid"

        async with factory() as session:
            token_row = await session.scalar(
                select(EmailVerificationToken).where(
                    EmailVerificationToken.membership_id == uuid.UUID(invited.json()["membership_id"])
                )
            )
            assert token_row is not None
            assert sent[0][1] != token_row.token_hash
            assert token_row.membership_id == uuid.UUID(invited.json()["membership_id"])
            audit = await session.scalar(
                select(AuditLog).where(
                    AuditLog.organization_id == org_id,
                    AuditLog.action == "member.invited",
                )
            )
            assert audit is not None
    finally:
        await client.aclose()
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_auth_context, None)
