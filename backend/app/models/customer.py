"""Organization-scoped customer records and related CRM data."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.customer_category import CustomerCategory
    from app.models.customer_address import CustomerAddress
    from app.models.customer_contact import CustomerContact
    from app.models.customer_note import CustomerNote


class Customer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_customers_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_customers_organization_code"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["category_id", "organization_id"], ["customer_categories.id", "customer_categories.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("customer_type IN ('individual', 'company')", name="customer_type_valid"),
        CheckConstraint("status IN ('active', 'inactive')", name="customer_status_valid"),
        CheckConstraint("credit_limit >= 0", name="customer_credit_limit_nonnegative"),
        CheckConstraint("(customer_type = 'individual' AND full_name IS NOT NULL AND company_name IS NULL) OR (customer_type = 'company' AND company_name IS NOT NULL)", name="customer_name_matches_type"),
        Index("ix_customers_org_name", "organization_id", "full_name", "company_name"),
        Index("ix_customers_org_email", "organization_id", "email"),
        Index("ix_customers_org_status", "organization_id", "status", "archived_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_type: Mapped[str] = mapped_column(String(16), nullable=False, default="company")
    full_name: Mapped[str | None] = mapped_column(String(200))
    company_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    alternative_phone: Mapped[str | None] = mapped_column(String(40))
    tax_identification_number: Mapped[str | None] = mapped_column(String(100))
    website: Mapped[str | None] = mapped_column(String(2048))
    category_id: Mapped[uuid.UUID | None] = mapped_column()
    credit_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD", server_default="USD")
    payment_terms: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    notes: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    category: Mapped["CustomerCategory | None"] = relationship(back_populates="customers", foreign_keys=[category_id, organization_id])
    addresses: Mapped[list["CustomerAddress"]] = relationship(back_populates="customer", cascade="all, delete-orphan", passive_deletes=True)
    contacts: Mapped[list["CustomerContact"]] = relationship(back_populates="customer", cascade="all, delete-orphan", passive_deletes=True)
    notes_history: Mapped[list["CustomerNote"]] = relationship(back_populates="customer", cascade="all, delete-orphan", passive_deletes=True)


class _CustomerChild(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __abstract__ = True
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)


class CustomerAddress(_CustomerChild):
    __tablename__ = "customer_addresses"
    __table_args__ = (
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="CASCADE"),
        CheckConstraint("address_type IN ('billing', 'shipping', 'other')", name="customer_address_type_valid"),
        Index("ix_customer_addresses_customer", "organization_id", "customer_id"),
        Index("uq_customer_addresses_default_billing", "organization_id", "customer_id", unique=True, postgresql_where=text("is_default_billing IS TRUE")),
        Index("uq_customer_addresses_default_shipping", "organization_id", "customer_id", unique=True, postgresql_where=text("is_default_shipping IS TRUE")),
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    address_type: Mapped[str] = mapped_column(String(16), nullable=False, default="other")
    street: Mapped[str] = mapped_column(String(300), nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str | None] = mapped_column(String(120))
    postal_code: Mapped[str | None] = mapped_column(String(32))
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    is_default_billing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_default_shipping: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    customer: Mapped[Customer] = relationship(back_populates="addresses", foreign_keys="CustomerAddress.customer_id,CustomerAddress.organization_id")


class CustomerContact(_CustomerChild):
    __tablename__ = "customer_contacts"
    __table_args__ = (
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="CASCADE"),
        Index("ix_customer_contacts_customer", "organization_id", "customer_id"),
        Index("uq_customer_contacts_primary", "organization_id", "customer_id", unique=True, postgresql_where=text("is_primary IS TRUE")),
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    department: Mapped[str | None] = mapped_column(String(120))
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    customer: Mapped[Customer] = relationship(back_populates="contacts", foreign_keys="CustomerContact.customer_id,CustomerContact.organization_id")


class CustomerNote(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "customer_notes"
    __table_args__ = (
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="CASCADE"),
        Index("ix_customer_notes_customer_created", "organization_id", "customer_id", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    customer: Mapped[Customer] = relationship(back_populates="notes_history", foreign_keys="CustomerNote.customer_id,CustomerNote.organization_id")
