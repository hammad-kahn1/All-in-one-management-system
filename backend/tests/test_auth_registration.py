"""PostgreSQL integration coverage for atomic owner onboarding."""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api import auth as auth_api
from app.core.database import get_session
from app.main import app
from app.models import (
    Branch,
    EmailVerificationToken,
    Membership,
    Organization,
    Permission,
    RefreshToken,
    Role,
    User,
    UserRole,
)
from app.auth.tokens import hash_token


@pytest.mark.asyncio
async def test_registration_verification_login_and_refresh_rotation(
    postgres_engine, monkeypatch
):
    factory = async_sessionmaker(postgres_engine, expire_on_commit=False)

    async def override_session():
        async with factory() as session:
            yield session

    sent: dict[str, str] = {}

    async def capture_email(recipient: str, token: str) -> None:
        sent[recipient] = token

    monkeypatch.setattr(auth_api, "send_verification_email", capture_email)
    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            registered = await client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Owner Example",
                    "email": "owner@example.invalid",
                    "password": "long enough development password",
                    "organization_name": "Example Company",
                    "organization_slug": "example-company",
                    "branch_name": "Head Office",
                    "branch_code": "HQ",
                },
            )
            assert registered.status_code == 201
            assert "owner@example.invalid" in sent

            async with factory() as session:
                user = await session.scalar(select(User).where(User.email == "owner@example.invalid"))
                organization = await session.scalar(select(Organization).where(Organization.slug == "example-company"))
                assert user is not None and organization is not None
                assert not user.is_active and not user.is_verified
                assert await session.scalar(select(Branch.id).where(Branch.organization_id == organization.id))
                membership = await session.scalar(select(Membership).where(Membership.user_id == user.id))
                assert membership is not None
                owner_role = await session.scalar(select(Role).where(Role.organization_id == organization.id, Role.name == "Business Owner"))
                assert owner_role is not None
                assert await session.scalar(select(UserRole.id).where(UserRole.membership_id == membership.id, UserRole.role_id == owner_role.id))
                assert await session.scalar(select(Permission.id)) is not None
                verification = await session.scalar(select(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id))
                assert verification is not None
                assert verification.token_hash == hash_token(sent["owner@example.invalid"])
                assert sent["owner@example.invalid"] not in verification.token_hash

            verified = await client.post(
                "/api/v1/auth/verify-email",
                json={"token": sent["owner@example.invalid"]},
            )
            assert verified.status_code == 200

            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.invalid", "password": "long enough development password"},
            )
            assert login.status_code == 200
            assert "bizflow_refresh" in client.cookies
            assert "bizflow_csrf" in client.cookies
            assert "refresh_token" not in login.json()

            first_refresh = client.cookies["bizflow_refresh"]
            csrf = client.cookies["bizflow_csrf"]
            rotated = await client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
            assert rotated.status_code == 200
            second_refresh = client.cookies["bizflow_refresh"]
            second_csrf = client.cookies["bizflow_csrf"]
            assert first_refresh != second_refresh

            client.cookies.set("bizflow_refresh", first_refresh)
            client.cookies.set("bizflow_csrf", second_csrf)
            replay = await client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": second_csrf}
            )
            assert replay.status_code == 401
            client.cookies.set("bizflow_refresh", second_refresh)
            client.cookies.set("bizflow_csrf", second_csrf)
            family_revoked = await client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": second_csrf}
            )
            assert family_revoked.status_code == 401

            async with factory() as session:
                records = (await session.scalars(select(RefreshToken))).all()
                assert all(record.token_hash not in {first_refresh, second_refresh} for record in records)
                assert any(record.token_hash == hash_token(first_refresh) for record in records)
    finally:
        app.dependency_overrides.pop(get_session, None)
