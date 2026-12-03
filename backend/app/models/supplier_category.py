"""Organization-scoped supplier categories."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.supplier import Supplier


class SupplierCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "supplier_categories"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_supplier_categories_id_organization"),
        UniqueConstraint("organization_id", "name", name="uq_supplier_categories_organization_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        Index("ix_supplier_categories_organization", "organization_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    suppliers: Mapped[list["Supplier"]] = relationship(back_populates="category", foreign_keys="Supplier.category_id,Supplier.organization_id", passive_deletes="all")
