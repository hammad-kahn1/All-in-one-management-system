"""Organization-scoped authorization role."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.role_permission import RolePermission
    from app.models.user_role import UserRole


class Role(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_roles_id_organization"),
        UniqueConstraint("organization_id", "name", name="uq_roles_organization_name"),
        ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        Index("ix_roles_organization_id", "organization_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_system_role: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    organization: Mapped["Organization"] = relationship(back_populates="roles")
    role_permissions: Mapped[list["RolePermission"]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    user_roles: Mapped[list["UserRole"]] = relationship(
        back_populates="role",
        primaryjoin="and_(Role.id == foreign(UserRole.role_id), "
        "Role.organization_id == UserRole.organization_id)",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
