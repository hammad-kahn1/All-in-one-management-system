"""Tenant-scoped purchasing, receiving, supplier bills, payments, and returns."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKeyConstraint, Index, JSON,
    Numeric, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

PURCHASING_JSON = JSON().with_variant(JSONB, "postgresql")
AMOUNT = Numeric(18, 6)
QTY = Numeric(18, 4)
RATE = Numeric(7, 4)


class PurchaseSequence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "purchase_sequences"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_purchase_sequences_id_organization"),
        Index("uq_purchase_seq_org_branch_type", "organization_id", "branch_id", "document_type", unique=True, postgresql_where=text("branch_id IS NOT NULL")),
        Index("uq_purchase_seq_org_global_type", "organization_id", "document_type", unique=True, postgresql_where=text("branch_id IS NULL")),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("next_number > 0", name="ck_purchase_sequences_positive"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    next_number: Mapped[int] = mapped_column(nullable=False, default=1, server_default="1")


class PurchaseRequisition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "purchase_requisitions"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_purchase_requisitions_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_purchase_requisitions_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_purchase_requisitions_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        ForeignKeyConstraint(["preferred_supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('draft','submitted','approved','rejected','cancelled')", name="ck_purchase_requisitions_status"),
        Index("ix_purchase_requisitions_org_status", "organization_id", "status", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    requested_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column()
    preferred_supplier_id: Mapped[uuid.UUID | None] = mapped_column()
    required_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    attachments: Mapped[list[dict]] = mapped_column(PURCHASING_JSON, nullable=False, default=list, server_default="[]")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)


class PurchaseRequisitionItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "purchase_requisition_items"
    __table_args__ = (
        ForeignKeyConstraint(["requisition_id", "organization_id"], ["purchase_requisitions.id", "purchase_requisitions.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["preferred_supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0", name="ck_purchase_requisition_items_qty"),
        Index("ix_purchase_requisition_items_parent", "organization_id", "requisition_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    requisition_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    preferred_supplier_id: Mapped[uuid.UUID | None] = mapped_column()
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000))


class PurchaseOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_purchase_orders_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_purchase_orders_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_purchase_orders_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["requisition_id", "organization_id"], ["purchase_requisitions.id", "purchase_requisitions.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("status IN ('draft','pending_approval','approved','sent','partially_received','received','cancelled')", name="ck_purchase_orders_status"),
        CheckConstraint("subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND additional_charges >= 0 AND grand_total >= 0", name="ck_purchase_orders_totals"),
        Index("ix_purchase_orders_org_status", "organization_id", "status", "order_date"),
        Index("ix_purchase_orders_supplier", "organization_id", "supplier_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    requisition_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    order_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    expected_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    additional_charges: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    supplier_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseOrderItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_purchase_order_items_id_organization"),
        ForeignKeyConstraint(["purchase_order_id", "organization_id"], ["purchase_orders.id", "purchase_orders.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND received_quantity >= 0 AND rejected_quantity >= 0 AND received_quantity + rejected_quantity <= quantity", name="ck_purchase_order_items_qty"),
        CheckConstraint("unit_price >= 0 AND discount_amount >= 0 AND tax_amount >= 0 AND line_total >= 0", name="ck_purchase_order_items_amounts"),
        Index("ix_purchase_order_items_parent", "organization_id", "purchase_order_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sku_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    unit_code_snapshot: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    received_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    rejected_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    unit_price: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False, default="none", server_default="none")
    discount_value: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    discount_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(RATE, nullable=False, default=0, server_default="0")
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    tax_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)


class GoodsReceipt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "goods_receipts"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_goods_receipts_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_goods_receipts_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_goods_receipts_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["purchase_order_id", "organization_id"], ["purchase_orders.id", "purchase_orders.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["received_by"], ["users.id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('posted','cancelled')", name="ck_goods_receipts_status"),
        Index("ix_goods_receipts_org_order", "organization_id", "purchase_order_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted", server_default="posted")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    received_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    override_reason: Mapped[str | None] = mapped_column(Text)


class GoodsReceiptItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "goods_receipt_items"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_goods_receipt_items_id_organization"),
        ForeignKeyConstraint(["goods_receipt_id", "organization_id"], ["goods_receipts.id", "goods_receipts.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["purchase_order_item_id", "organization_id"], ["purchase_order_items.id", "purchase_order_items.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["location_id", "organization_id", "warehouse_id"], ["warehouse_locations.id", "warehouse_locations.organization_id", "warehouse_locations.warehouse_id"], ondelete="RESTRICT"),
        CheckConstraint("received_quantity >= 0 AND rejected_quantity >= 0 AND damaged_quantity >= 0 AND missing_quantity >= 0", name="ck_goods_receipt_items_qty"),
        CheckConstraint("received_quantity + rejected_quantity + damaged_quantity + missing_quantity > 0", name="ck_goods_receipt_items_nonempty"),
        Index("ix_goods_receipt_items_parent", "organization_id", "goods_receipt_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_order_item_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    received_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    rejected_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    damaged_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    missing_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    batch_number: Mapped[str | None] = mapped_column(String(80))
    lot_number: Mapped[str | None] = mapped_column(String(80))
    expiry_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(String(1000))


class SupplierBill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "supplier_bills"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_supplier_bills_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_supplier_bills_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_supplier_bills_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["purchase_order_id", "organization_id"], ["purchase_orders.id", "purchase_orders.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('draft','posted','partially_paid','paid','overdue','cancelled')", name="ck_supplier_bills_status"),
        CheckConstraint("subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND additional_charges >= 0 AND grand_total >= 0 AND paid_amount >= 0", name="ck_supplier_bills_totals"),
        Index("ix_supplier_bills_org_status", "organization_id", "status", "due_date"),
        Index("ix_supplier_bills_supplier_invoice", "organization_id", "supplier_id", "supplier_invoice_number"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    supplier_invoice_number: Mapped[str] = mapped_column(String(80), nullable=False)
    supplier_invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    subtotal: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    additional_charges: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupplierBillItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "supplier_bill_items"
    __table_args__ = (
        ForeignKeyConstraint(["supplier_bill_id", "organization_id"], ["supplier_bills.id", "supplier_bills.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["purchase_order_item_id", "organization_id"], ["purchase_order_items.id", "purchase_order_items.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND line_total >= 0", name="ck_supplier_bill_items_amounts"),
        Index("ix_supplier_bill_items_parent", "organization_id", "supplier_bill_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    supplier_bill_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_order_item_id: Mapped[uuid.UUID | None] = mapped_column()
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    description_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(RATE, nullable=False, default=0, server_default="0")
    tax_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    line_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)


class SupplierPayment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_supplier_payments_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_supplier_payments_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_supplier_payments_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        CheckConstraint("amount > 0 AND allocated_amount >= 0 AND allocated_amount <= amount", name="ck_supplier_payments_amounts"),
        CheckConstraint("status IN ('posted','reversed')", name="ck_supplier_payments_status"),
        Index("ix_supplier_payments_supplier", "organization_id", "supplier_id", "payment_date"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted", server_default="posted")
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(nullable=False)


class SupplierPaymentAllocation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "supplier_payment_allocations"
    __table_args__ = (
        ForeignKeyConstraint(["supplier_payment_id", "organization_id"], ["supplier_payments.id", "supplier_payments.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["supplier_bill_id", "organization_id"], ["supplier_bills.id", "supplier_bills.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("amount > 0", name="ck_supplier_payment_allocations_amount"),
        Index("ix_supplier_payment_allocations_bill", "organization_id", "supplier_bill_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    supplier_payment_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    supplier_bill_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)


class PurchaseReturn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "purchase_returns"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_purchase_returns_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_purchase_returns_org_number"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_purchase_returns_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["suppliers.id", "suppliers.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["purchase_order_id", "organization_id"], ["purchase_orders.id", "purchase_orders.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["goods_receipt_id", "organization_id"], ["goods_receipts.id", "goods_receipts.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('draft','posted','credited','cancelled')", name="ck_purchase_returns_status"),
        CheckConstraint("total_amount >= 0", name="ck_purchase_returns_total"),
        Index("ix_purchase_returns_org_status", "organization_id", "status", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    supplier_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    goods_receipt_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="posted", server_default="posted")
    return_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    credit_note_number: Mapped[str | None] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseReturnItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "purchase_return_items"
    __table_args__ = (
        ForeignKeyConstraint(["purchase_return_id", "organization_id"], ["purchase_returns.id", "purchase_returns.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["purchase_order_item_id", "organization_id"], ["purchase_order_items.id", "purchase_order_items.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["goods_receipt_item_id", "organization_id"], ["goods_receipt_items.id", "goods_receipt_items.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["location_id", "organization_id", "warehouse_id"], ["warehouse_locations.id", "warehouse_locations.organization_id", "warehouse_locations.warehouse_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND unit_price >= 0 AND line_total >= 0", name="ck_purchase_return_items_amounts"),
        Index("ix_purchase_return_items_parent", "organization_id", "purchase_return_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_return_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_order_item_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    goods_receipt_item_id: Mapped[uuid.UUID | None] = mapped_column()
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000))
