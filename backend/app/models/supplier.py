"""Organization-scoped supplier records and related CRM data."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.supplier_category import SupplierCategory
    from app.models.supplier_address import SupplierAddress
    from app.models.supplier_contact import SupplierContact
    from app.models.supplier_note import SupplierNote


class Supplier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_suppliers_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_suppliers_organization_code"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["category_id", "organization_id"], ["supplier_categories.id", "supplier_categories.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('active', 'inactive')", name="supplier_status_valid"),
        Index("ix_suppliers_org_name", "organization_id", "company_name"),
        Index("ix_suppliers_org_email", "organization_id", "email"),
        Index("ix_suppliers_org_status", "organization_id", "status", "archived_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_person: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    alternative_phone: Mapped[str | None] = mapped_column(String(40))
    tax_identification_number: Mapped[str | None] = mapped_column(String(100))
    website: Mapped[str | None] = mapped_column(String(2048))
    category_id: Mapped[uuid.UUID | None] = mapped_column()
    payment_terms: Mapped[str | None] = mapped_column(String(120))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD", server_default="USD")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    notes: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    category: Mapped["SupplierCategory | None"] = relationship(back_populates="suppliers", foreign_keys=[category_id, organization_id])
    addresses: Mapped[list["SupplierAddress"]] = relationship(back_populates="supplier", cascade="all, delete-orphan", passive_deletes=True)
    contacts: Mapped[list["SupplierContact"]] = relationship(back_populates="supplier", cascade="all, delete-orphan", passive_deletes=True)
    notes_history: Mapped[list["SupplierNote"]] = relationship(back_populates="supplier", cascade="all, delete-orphan", passive_deletes=True)


class _SupplierChild(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __abstract__ = True
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)


class SupplierAddress(_SupplierChild):
    __tablename__ = "supplier_addresses"
    __table_args__ = (
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="CASCADE"),
        CheckConstraint("address_type IN ('billing', 'shipping', 'other')", name="supplier_address_type_valid"),
        Index("ix_supplier_addresses_supplier", "organization_id", "supplier_id"),
        Index("uq_supplier_addresses_default_billing", "organization_id", "supplier_id", unique=True, postgresql_where=text("is_default_billing IS TRUE")),
        Index("uq_supplier_addresses_default_shipping", "organization_id", "supplier_id", unique=True, postgresql_where=text("is_default_shipping IS TRUE")),
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    address_type: Mapped[str] = mapped_column(String(16), nullable=False, default="other")
    street: Mapped[str] = mapped_column(String(300), nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str | None] = mapped_column(String(120))
    postal_code: Mapped[str | None] = mapped_column(String(32))
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    is_default_billing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_default_shipping: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    supplier: Mapped[Supplier] = relationship(back_populates="addresses", foreign_keys="SupplierAddress.supplier_id,SupplierAddress.organization_id")


class SupplierContact(_SupplierChild):
    __tablename__ = "supplier_contacts"
    __table_args__ = (
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="CASCADE"),
        Index("ix_supplier_contacts_supplier", "organization_id", "supplier_id"),
        Index("uq_supplier_contacts_primary", "organization_id", "supplier_id", unique=True, postgresql_where=text("is_primary IS TRUE")),
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    department: Mapped[str | None] = mapped_column(String(120))
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    supplier: Mapped[Supplier] = relationship(back_populates="contacts", foreign_keys="SupplierContact.supplier_id,SupplierContact.organization_id")


class SupplierNote(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "supplier_notes"
    __table_args__ = (
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="CASCADE"),
        Index("ix_supplier_notes_supplier_created", "organization_id", "supplier_id", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    supplier: Mapped[Supplier] = relationship(back_populates="notes_history", foreign_keys="SupplierNote.supplier_id,SupplierNote.organization_id")
