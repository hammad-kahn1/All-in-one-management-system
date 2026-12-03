"""Organization-owned physical or logical business location."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.user_role import UserRole


class Branch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "branches"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_branches_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_branches_organization_code"),
        UniqueConstraint("organization_id", "name", name="uq_branches_organization_name"),
        ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        Index("ix_branches_organization_id", "organization_id"),
        Index("ix_branches_name", "name"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(40))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    organization: Mapped["Organization"] = relationship(back_populates="branches")
    user_roles: Mapped[list["UserRole"]] = relationship(
        back_populates="branch",
        primaryjoin="and_(Branch.id == foreign(UserRole.branch_id), "
        "Branch.organization_id == UserRole.organization_id)",
        passive_deletes="all",
    )
