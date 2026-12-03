"""Tenant-scoped sales documents and financial transaction snapshots."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKeyConstraint, Index, JSON, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

SALES_JSON = JSON().with_variant(JSONB, "postgresql")
AMOUNT = Numeric(18, 6)
QUANTITY = Numeric(18, 4)


class SalesSequence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sales_sequences"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_sales_sequences_id_organization"),
        Index("uq_sales_sequence_org_branch_type", "organization_id", "branch_id", "document_type", unique=True, postgresql_where=text("branch_id IS NOT NULL")),
        Index("uq_sales_sequence_org_global_type", "organization_id", "document_type", unique=True, postgresql_where=text("branch_id IS NULL")),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("next_number > 0", name="sales_sequence_positive"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    next_number: Mapped[int] = mapped_column(nullable=False, default=1, server_default="1")


class Quotation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "quotations"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_quotations_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_quotations_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_quotations_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["sales_rep_id"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("status IN ('draft', 'sent', 'accepted', 'rejected', 'expired', 'converted')", name="quotation_status_valid"),
        CheckConstraint("subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND grand_total >= 0", name="quotation_totals_nonnegative"),
        Index("ix_quotations_org_status_date", "organization_id", "status", "issue_date"),
        Index("ix_quotations_customer", "organization_id", "customer_id", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sales_rep_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    issue_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    expiration_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    delivery_address: Mapped[str | None] = mapped_column(Text)
    customer_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    customer_email_snapshot: Mapped[str | None] = mapped_column(String(320))
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    converted_order_id: Mapped[uuid.UUID | None] = mapped_column()


class QuotationItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "quotation_items"
    __table_args__ = (
        ForeignKeyConstraint(["quotation_id", "organization_id"], ["quotations.id", "quotations.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND discount_amount >= 0 AND tax_amount >= 0 AND line_total >= 0", name="quotation_item_amounts_valid"),
        Index("ix_quotation_items_parent", "organization_id", "quotation_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quotation_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    unit_code_snapshot: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    discount_value: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0)
    discount_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tax_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)


class SalesOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sales_orders"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_sales_orders_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_sales_orders_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_sales_orders_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["quotation_id", "organization_id"], ["quotations.id", "quotations.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["sales_rep_id"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("status IN ('draft', 'pending_approval', 'confirmed', 'partially_fulfilled', 'fulfilled', 'cancelled')", name="sales_order_status_valid"),
        CheckConstraint("subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND grand_total >= 0", name="sales_order_totals_nonnegative"),
        Index("ix_sales_orders_org_status_date", "organization_id", "status", "order_date"),
        Index("ix_sales_orders_customer", "organization_id", "customer_id", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column()
    sales_rep_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    order_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    delivery_address: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    customer_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SalesOrderItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "sales_order_items"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_sales_order_items_id_organization"),
        ForeignKeyConstraint(["sales_order_id", "organization_id"], ["sales_orders.id", "sales_orders.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND fulfilled_quantity >= 0 AND fulfilled_quantity <= quantity AND unit_price >= 0 AND line_total >= 0", name="sales_order_item_amounts_valid"),
        Index("ix_sales_order_items_parent", "organization_id", "sales_order_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sales_order_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    unit_code_snapshot: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    fulfilled_quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False, default=0)
    unit_price: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    discount_value: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0)
    discount_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tax_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column()


class Invoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_invoices_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_invoices_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_invoices_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["sales_order_id", "organization_id"], ["sales_orders.id", "sales_orders.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('draft', 'issued', 'partially_paid', 'paid', 'overdue', 'cancelled', 'credited')", name="invoice_status_valid"),
        CheckConstraint("subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND grand_total >= 0", name="invoice_totals_nonnegative"),
        Index("uq_invoice_order_once", "organization_id", "sales_order_id", unique=True, postgresql_where=text("sales_order_id IS NOT NULL")),
        Index("ix_invoices_org_status_due", "organization_id", "status", "due_date"),
        Index("ix_invoices_customer", "organization_id", "customer_id", "issue_date"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sales_order_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    issue_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    due_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    customer_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    customer_email_snapshot: Mapped[str | None] = mapped_column(String(320))
    customer_address_snapshot: Mapped[str | None] = mapped_column(Text)
    organization_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    organization_address_snapshot: Mapped[str | None] = mapped_column(Text)
    organization_email_snapshot: Mapped[str | None] = mapped_column(String(320))
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    payment_instructions: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InvoiceItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "invoice_items"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_invoice_items_id_organization"),
        ForeignKeyConstraint(["invoice_id", "organization_id"], ["invoices.id", "invoices.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["sales_order_item_id", "organization_id"], ["sales_order_items.id", "sales_order_items.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND line_total >= 0", name="invoice_item_amounts_valid"),
        Index("ix_invoice_items_parent", "organization_id", "invoice_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sales_order_item_id: Mapped[uuid.UUID | None] = mapped_column()
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    unit_code_snapshot: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)


class Payment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_payments_id_organization"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_payments_idempotency"),
        UniqueConstraint("organization_id", "number", name="uq_payments_org_number"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("amount > 0 AND allocated_amount >= 0 AND allocated_amount <= amount AND status IN ('received', 'reversed', 'refunded', 'partially_refunded')", name="payment_amount_status_valid"),
        Index("ix_payments_customer_date", "organization_id", "customer_id", "payment_date"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="received", server_default="received")
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentAllocation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_payment_allocations_idempotency"),
        ForeignKeyConstraint(["payment_id", "organization_id"], ["payments.id", "payments.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["invoice_id", "organization_id"], ["invoices.id", "invoices.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("amount > 0 AND status IN ('active', 'reversed')", name="payment_allocation_valid"),
        Index("ix_payment_allocations_invoice", "organization_id", "invoice_id", "status"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    allocated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CreditNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "credit_notes"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_credit_notes_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_credit_notes_org_number"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["invoice_id", "organization_id"], ["invoices.id", "invoices.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["credit_note_id", "organization_id"], ["credit_notes.id", "credit_notes.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("amount > 0 AND status IN ('issued', 'cancelled')", name="credit_note_valid"),
        Index("ix_credit_notes_invoice", "organization_id", "invoice_id", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="issued", server_default="issued")
    created_by: Mapped[uuid.UUID | None] = mapped_column()


class CreditNoteItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "credit_note_items"
    __table_args__ = (
        ForeignKeyConstraint(["credit_note_id", "organization_id"], ["credit_notes.id", "credit_notes.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND amount >= 0", name="credit_note_item_amounts_valid"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    credit_note_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column()
    description_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False, default=1)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)


class SalesReturn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sales_returns"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_sales_returns_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_sales_returns_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_sales_returns_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["customer_id", "organization_id"], ["customers.id", "customers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["invoice_id", "organization_id"], ["invoices.id", "invoices.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["credit_note_id", "organization_id"], ["credit_notes.id", "credit_notes.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('draft', 'pending_approval', 'approved', 'rejected', 'received', 'refunded', 'completed')", name="sales_return_status_valid"),
        Index("ix_sales_returns_org_status", "organization_id", "status", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    refundable_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    approved_by: Mapped[uuid.UUID | None] = mapped_column()


class SalesReturnItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "sales_return_items"
    __table_args__ = (
        ForeignKeyConstraint(["sales_return_id", "organization_id"], ["sales_returns.id", "sales_returns.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["invoice_item_id", "organization_id"], ["invoice_items.id", "invoice_items.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["restock_warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND unit_amount >= 0 AND restock_quantity >= 0 AND restock_quantity <= quantity", name="sales_return_item_valid"),
        Index("ix_sales_return_items_parent", "organization_id", "sales_return_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sales_return_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    invoice_item_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    unit_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    restock_quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False, default=0)
    restock_warehouse_id: Mapped[uuid.UUID | None] = mapped_column()
    condition: Mapped[str] = mapped_column(String(24), nullable=False, default="damaged")


class Refund(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_refunds_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["payment_id", "organization_id"], ["payments.id", "payments.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["credit_note_id", "organization_id"], ["credit_notes.id", "credit_notes.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["invoice_id", "organization_id"], ["invoices.id", "invoices.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("amount > 0", name="refund_amount_positive"),
        Index("ix_refunds_org_payment", "organization_id", "payment_id", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column()
    invoice_id: Mapped[uuid.UUID | None] = mapped_column()
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
