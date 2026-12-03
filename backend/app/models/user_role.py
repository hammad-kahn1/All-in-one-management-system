"""A role assigned to a membership, optionally limited to one branch."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKeyConstraint, Index, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.branch import Branch
    from app.models.membership import Membership
    from app.models.role import Role


class UserRole(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        ForeignKeyConstraint(
            ["membership_id", "organization_id"],
            ["memberships.id", "memberships.organization_id"],
            ondelete="CASCADE",
            name="fk_user_roles_membership_organization",
        ),
        ForeignKeyConstraint(
            ["role_id", "organization_id"],
            ["roles.id", "roles.organization_id"],
            ondelete="CASCADE",
            name="fk_user_roles_role_organization",
        ),
        ForeignKeyConstraint(
            ["branch_id", "organization_id"],
            ["branches.id", "branches.organization_id"],
            ondelete="RESTRICT",
            name="fk_user_roles_branch_organization",
        ),
        Index(
            "uq_user_roles_membership_role_global",
            "membership_id",
            "role_id",
            unique=True,
            postgresql_where=text("branch_id IS NULL"),
        ),
        Index(
            "uq_user_roles_membership_role_branch",
            "membership_id",
            "role_id",
            "branch_id",
            unique=True,
            postgresql_where=text("branch_id IS NOT NULL"),
        ),
        Index("ix_user_roles_organization_id", "organization_id"),
        Index("ix_user_roles_role_id", "role_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    membership_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))

    membership: Mapped["Membership"] = relationship(
        back_populates="user_roles",
        primaryjoin="and_(Membership.id == foreign(UserRole.membership_id), "
        "Membership.organization_id == UserRole.organization_id)",
    )
    role: Mapped["Role"] = relationship(
        back_populates="user_roles",
        primaryjoin="and_(Role.id == foreign(UserRole.role_id), "
        "Role.organization_id == UserRole.organization_id)",
    )
    branch: Mapped["Branch | None"] = relationship(
        back_populates="user_roles",
        primaryjoin="and_(Branch.id == foreign(UserRole.branch_id), "
        "Branch.organization_id == UserRole.organization_id)",
    )
