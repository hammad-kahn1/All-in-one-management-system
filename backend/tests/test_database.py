"""PostgreSQL-backed persistence and constraint checks."""

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import (
    Branch,
    Membership,
    Organization,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.db.seed import seed_development_data

pytestmark = pytest.mark.asyncio


def _organization(name: str, slug: str) -> Organization:
    return Organization(name=name, slug=slug)


async def test_postgresql_connection(postgres_engine):
    async with postgres_engine.connect() as connection:
        assert (await connection.execute(text("SELECT 1"))).scalar_one() == 1


async def test_create_organization_and_branch(postgres_engine):
    factory = async_sessionmaker(postgres_engine, expire_on_commit=False)
    async with factory() as session:
        organization = _organization("Northwind", "northwind")
        organization.branches.append(Branch(name="Central", code="CTR"))
        session.add(organization)
        await session.commit()
        await session.refresh(organization)

        assert organization.id is not None
        assert organization.created_at.tzinfo is not None
        assert organization.branches[0].organization_id == organization.id


async def test_membership_and_user_role_relationships(postgres_engine):
    factory = async_sessionmaker(postgres_engine, expire_on_commit=False)
    async with factory() as session:
        organization = _organization("Example", "example")
        branch = Branch(name="Main", code="MAIN")
        user = User(
            full_name="Demo User",
            email="demo@example.invalid",
            password_hash="not-a-real-password-hash",
        )
        role = Role(name="Viewer", is_system_role=True)
        permission = Permission(key="organization.read", description="Read organization.")
        organization.branches.append(branch)
        organization.roles.append(role)
        membership = Membership(user=user, status="active")
        organization.memberships.append(membership)
        session.add_all([organization, permission])
        await session.flush()

        role_permission = RolePermission(role=role, permission=permission)
        assignment = UserRole(
            organization_id=organization.id,
            membership=membership,
            role=role,
            branch=branch,
        )
        session.add_all([role_permission, assignment])
        await session.commit()

        assert membership.user.email == "demo@example.invalid"
        assert assignment.membership.organization_id == organization.id
        assert assignment.role.name == "Viewer"
        assert assignment.branch.code == "MAIN"
        assert role.role_permissions[0].permission.key == "organization.read"


async def test_organization_slug_is_unique(postgres_engine):
    factory = async_sessionmaker(postgres_engine)
    async with factory() as session:
        session.add(_organization("One", "same-slug"))
        await session.commit()
        session.add(_organization("Two", "same-slug"))
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_user_email_is_case_insensitively_unique(postgres_engine):
    factory = async_sessionmaker(postgres_engine)
    async with factory() as session:
        session.add_all(
            [
                User(full_name="First", email="person@example.invalid", password_hash="hash"),
                User(full_name="Second", email="PERSON@example.invalid", password_hash="hash"),
            ]
        )
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_membership_is_unique_per_organization_and_user(postgres_engine):
    factory = async_sessionmaker(postgres_engine)
    async with factory() as session:
        organization = _organization("Tenant", "tenant")
        user = User(full_name="Member", email="member@example.invalid", password_hash="hash")
        session.add_all([organization, user])
        await session.flush()
        session.add_all(
            [
                Membership(organization_id=organization.id, user_id=user.id),
                Membership(organization_id=organization.id, user_id=user.id),
            ]
        )
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_cross_organization_role_assignment_is_rejected(postgres_engine):
    factory = async_sessionmaker(postgres_engine)
    async with factory() as session:
        first = _organization("First", "first")
        second = _organization("Second", "second")
        user = User(full_name="Member", email="member@example.invalid", password_hash="hash")
        session.add_all([first, second, user])
        await session.flush()
        membership = Membership(organization_id=first.id, user_id=user.id)
        role = Role(organization_id=second.id, name="Other Tenant Role")
        session.add_all([membership, role])
        await session.flush()
        session.add(
            UserRole(
                organization_id=first.id,
                membership_id=membership.id,
                role_id=role.id,
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_cross_organization_branch_assignment_is_rejected(postgres_engine):
    factory = async_sessionmaker(postgres_engine)
    async with factory() as session:
        first = _organization("First", "first")
        second = _organization("Second", "second")
        user = User(full_name="Member", email="member@example.invalid", password_hash="hash")
        first_branch = Branch(name="Local", code="LOCAL")
        foreign_branch = Branch(name="Foreign", code="FOREIGN")
        first.branches.append(first_branch)
        second.branches.append(foreign_branch)
        session.add_all([first, second, user])
        await session.flush()
        membership = Membership(organization_id=first.id, user_id=user.id)
        role = Role(organization_id=first.id, name="Local Role")
        session.add_all([membership, role])
        await session.flush()
        session.add(
            UserRole(
                organization_id=first.id,
                membership_id=membership.id,
                role_id=role.id,
                branch_id=foreign_branch.id,
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_foreign_key_rejects_unknown_organization(postgres_engine):
    factory = async_sessionmaker(postgres_engine)
    async with factory() as session:
        session.add(
            Branch(
                organization_id=uuid.uuid4(),
                name="Orphan",
                code="ORPHAN",
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_development_seed_is_idempotent(postgres_engine):
    factory = async_sessionmaker(postgres_engine, expire_on_commit=False)
    await seed_development_data(factory)
    await seed_development_data(factory)

    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(Organization)) == 1
        assert await session.scalar(select(func.count()).select_from(Branch)) == 1
        assert await session.scalar(select(func.count()).select_from(Permission)) == 30
        assert await session.scalar(select(func.count()).select_from(Role)) == 8
        assert await session.scalar(select(func.count()).select_from(User)) == 0
