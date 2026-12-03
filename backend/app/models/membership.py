"""A user's organization-scoped membership."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.user import User
    from app.models.user_role import UserRole


class Membership(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_memberships_id_organization"),
        UniqueConstraint("organization_id", "user_id", name="uq_memberships_organization_user"),
        CheckConstraint(
            "status IN ('invited', 'active', 'suspended', 'revoked')",
            name="membership_status_valid",
        ),
        Index("ix_memberships_user_id", "user_id"),
        Index("ix_memberships_organization_status", "organization_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())

    organization: Mapped["Organization"] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship(back_populates="memberships")
    user_roles: Mapped[list["UserRole"]] = relationship(
        back_populates="membership",
        primaryjoin="and_(Membership.id == foreign(UserRole.membership_id), "
        "Membership.organization_id == UserRole.organization_id)",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
