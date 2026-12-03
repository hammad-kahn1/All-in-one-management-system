"""Tenant-owned product, warehouse, and perpetual inventory ledger models."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, JSON, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

JSON_OBJECT = JSON().with_variant(JSONB, "postgresql")
QTY = Numeric(18, 4)
MONEY = Numeric(18, 6)


class ProductCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_categories"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_product_categories_id_organization"),
        UniqueConstraint("organization_id", "name", name="uq_product_categories_organization_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["parent_id", "organization_id"], ["product_categories.id", "product_categories.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('active', 'inactive')", name="product_category_status_valid"),
        Index("ix_product_categories_organization", "organization_id", "status"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")


class ProductBrand(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_brands"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_product_brands_id_organization"),
        UniqueConstraint("organization_id", "name", name="uq_product_brands_organization_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        CheckConstraint("status IN ('active', 'inactive')", name="product_brand_status_valid"),
        Index("ix_product_brands_organization", "organization_id", "status"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    logo_url: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")


class UnitOfMeasure(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "units_of_measure"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_units_of_measure_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_units_of_measure_organization_code"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        CheckConstraint("factor_to_base > 0", name="uom_factor_positive"),
        Index("ix_units_of_measure_organization", "organization_id", "dimension"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    dimension: Mapped[str] = mapped_column(String(32), nullable=False)
    factor_to_base: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=1)
    is_base_unit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_products_id_organization"),
        UniqueConstraint("organization_id", "sku", name="uq_products_organization_sku"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["category_id", "organization_id"], ["product_categories.id", "product_categories.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["brand_id", "organization_id"], ["product_brands.id", "product_brands.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("product_type IN ('simple', 'variant_parent', 'variant')", name="product_type_valid"),
        CheckConstraint("status IN ('active', 'inactive')", name="product_status_valid"),
        CheckConstraint("purchase_price >= 0 AND selling_price >= 0", name="product_prices_nonnegative"),
        CheckConstraint("minimum_stock >= 0 AND reorder_level >= 0 AND reorder_quantity >= 0", name="product_reorder_values_nonnegative"),
        Index("ix_products_org_name", "organization_id", "name"),
        Index("ix_products_org_barcode", "organization_id", "barcode"),
        Index("uq_products_org_barcode", "organization_id", "barcode", unique=True, postgresql_where=text("barcode IS NOT NULL")),
        Index("ix_products_org_status", "organization_id", "status", "archived_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    product_type: Mapped[str] = mapped_column(String(24), nullable=False, default="simple", server_default="simple")
    category_id: Mapped[uuid.UUID | None] = mapped_column()
    brand_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=0, server_default="0")
    selling_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=0, server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, default=0, server_default="0")
    minimum_stock: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    reorder_level: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    reorder_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    tags: Mapped[list[str]] = mapped_column(JSON_OBJECT, nullable=False, default=list, server_default="[]")
    specifications: Mapped[dict[str, Any]] = mapped_column(JSON_OBJECT, nullable=False, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductVariant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_product_variants_id_organization"),
        UniqueConstraint("id", "organization_id", "product_id", name="uq_product_variants_id_organization_product"),
        UniqueConstraint("product_id", "organization_id", "sku", name="uq_product_variants_product_sku"),
        UniqueConstraint("organization_id", "sku", name="uq_product_variants_organization_sku"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="CASCADE"),
        CheckConstraint("purchase_price IS NULL OR purchase_price >= 0", name="variant_purchase_price_nonnegative"),
        CheckConstraint("selling_price IS NULL OR selling_price >= 0", name="variant_selling_price_nonnegative"),
        Index("ix_product_variants_org_product", "organization_id", "product_id"),
        Index("uq_product_variants_org_barcode", "organization_id", "barcode", unique=True, postgresql_where=text("barcode IS NOT NULL")),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON_OBJECT, nullable=False, default=dict, server_default="{}")
    purchase_price: Mapped[Decimal | None] = mapped_column(MONEY)
    selling_price: Mapped[Decimal | None] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductImage(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "product_images"
    __table_args__ = (
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="CASCADE"),
        Index("ix_product_images_org_product", "organization_id", "product_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    image_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    alt_text: Mapped[str | None] = mapped_column(String(240))
    sort_order: Mapped[int] = mapped_column(nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Warehouse(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_warehouses_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_warehouses_organization_code"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["manager_user_id"], ["users.id"], ondelete="SET NULL"),
        Index("ix_warehouses_organization_status", "organization_id", "is_active"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    manager_user_id: Mapped[uuid.UUID | None] = mapped_column()
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    address: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WarehouseLocation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "warehouse_locations"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_warehouse_locations_id_organization"),
        UniqueConstraint("id", "organization_id", "warehouse_id", name="uq_warehouse_locations_id_org_warehouse"),
        UniqueConstraint("warehouse_id", "organization_id", "code", name="uq_warehouse_locations_warehouse_code"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="CASCADE"),
        Index("ix_warehouse_locations_warehouse", "organization_id", "warehouse_id", "is_active"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    zone: Mapped[str | None] = mapped_column(String(40))
    aisle: Mapped[str | None] = mapped_column(String(40))
    rack: Mapped[str | None] = mapped_column(String(40))
    shelf: Mapped[str | None] = mapped_column(String(40))
    bin: Mapped[str | None] = mapped_column(String(40))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class StockBalance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stock_balances"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_stock_balances_id_organization"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["location_id", "organization_id", "warehouse_id"], ["warehouse_locations.id", "warehouse_locations.organization_id", "warehouse_locations.warehouse_id"], ondelete="RESTRICT"),
        CheckConstraint("on_hand >= 0 AND reserved >= 0 AND reserved <= on_hand", name="stock_balance_nonnegative"),
        Index("ix_stock_balances_org_product", "organization_id", "product_id", "warehouse_id"),
        Index("uq_stock_balance_simple_global", "organization_id", "warehouse_id", "product_id", unique=True, postgresql_where=text("variant_id IS NULL AND location_id IS NULL")),
        Index("uq_stock_balance_variant_global", "organization_id", "warehouse_id", "product_id", "variant_id", unique=True, postgresql_where=text("variant_id IS NOT NULL AND location_id IS NULL")),
        Index("uq_stock_balance_simple_location", "organization_id", "warehouse_id", "product_id", "location_id", unique=True, postgresql_where=text("variant_id IS NULL AND location_id IS NOT NULL")),
        Index("uq_stock_balance_variant_location", "organization_id", "warehouse_id", "product_id", "variant_id", "location_id", unique=True, postgresql_where=text("variant_id IS NOT NULL AND location_id IS NOT NULL")),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    on_hand: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    reserved: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    average_cost: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=0, server_default="0")


class StockMovement(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_stock_movements_org_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["location_id", "organization_id", "warehouse_id"], ["warehouse_locations.id", "warehouse_locations.organization_id", "warehouse_locations.warehouse_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND base_quantity > 0", name="stock_movement_quantity_positive"),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="stock_movement_cost_nonnegative"),
        CheckConstraint("movement_type IN ('opening_stock', 'stock_receipt', 'stock_issue', 'stock_adjustment_increase', 'stock_adjustment_decrease', 'transfer_out', 'transfer_in', 'reservation', 'reservation_release')", name="stock_movement_type_valid"),
        Index("ix_stock_movements_org_created", "organization_id", "created_at"),
        Index("ix_stock_movements_stock_key", "organization_id", "warehouse_id", "product_id", "variant_id", "created_at"),
        Index("ix_stock_movements_reference", "organization_id", "reference_type", "reference_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    base_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    stock_delta: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    reserved_delta: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    unit_cost: Mapped[Decimal | None] = mapped_column(MONEY)
    reference_type: Mapped[str | None] = mapped_column(String(40))
    reference_id: Mapped[uuid.UUID | None] = mapped_column()
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000))
    details: Mapped[dict[str, Any]] = mapped_column(JSON_OBJECT, nullable=False, default=dict, server_default="{}")
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class StockAdjustment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stock_adjustments"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_stock_adjustments_id_organization"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_stock_adjustments_org_idempotency"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'posted')", name="stock_adjustment_status_valid"),
        Index("ix_stock_adjustments_org_status", "organization_id", "status", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", server_default="pending")
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StockAdjustmentItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "stock_adjustment_items"
    __table_args__ = (
        ForeignKeyConstraint(["adjustment_id", "organization_id"], ["stock_adjustments.id", "stock_adjustments.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["location_id", "organization_id"], ["warehouse_locations.id", "warehouse_locations.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("system_quantity >= 0 AND counted_quantity >= 0", name="adjustment_quantities_nonnegative"),
        Index("ix_stock_adjustment_items_parent", "organization_id", "adjustment_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    adjustment_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    system_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    counted_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)


class StockTransfer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stock_transfers"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_stock_transfers_id_organization"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_stock_transfers_org_idempotency"),
        ForeignKeyConstraint(["source_warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["destination_warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("status IN ('draft', 'pending_approval', 'approved', 'in_transit', 'partially_received', 'completed', 'rejected', 'cancelled')", name="stock_transfer_status_valid"),
        CheckConstraint("source_warehouse_id <> destination_warehouse_id", name="stock_transfer_warehouses_differ"),
        Index("ix_stock_transfers_org_status", "organization_id", "status", "created_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    source_warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    destination_warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", server_default="draft")
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000))
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    approved_by: Mapped[uuid.UUID | None] = mapped_column()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StockTransferItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "stock_transfer_items"
    __table_args__ = (
        ForeignKeyConstraint(["transfer_id", "organization_id"], ["stock_transfers.id", "stock_transfers.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["source_location_id", "organization_id"], ["warehouse_locations.id", "warehouse_locations.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["destination_location_id", "organization_id"], ["warehouse_locations.id", "warehouse_locations.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["unit_id", "organization_id"], ["units_of_measure.id", "units_of_measure.organization_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND received_quantity >= 0 AND received_quantity <= quantity", name="stock_transfer_item_quantities_valid"),
        Index("ix_stock_transfer_items_parent", "organization_id", "transfer_id"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    transfer_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    source_location_id: Mapped[uuid.UUID | None] = mapped_column()
    destination_location_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    base_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    received_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    received_base_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    unit_cost: Mapped[Decimal] = mapped_column(MONEY, nullable=False)


class StockReservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_stock_reservations_org_idempotency"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["location_id", "organization_id", "warehouse_id"], ["warehouse_locations.id", "warehouse_locations.organization_id", "warehouse_locations.warehouse_id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0 AND released_quantity >= 0 AND released_quantity <= quantity", name="stock_reservation_quantities_valid"),
        CheckConstraint("status IN ('active', 'released', 'expired')", name="stock_reservation_status_valid"),
        Index("ix_stock_reservations_active", "organization_id", "status", "expires_at"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    unit_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    base_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    released_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    reference_type: Mapped[str | None] = mapped_column(String(40))
    reference_id: Mapped[uuid.UUID | None] = mapped_column()
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReorderRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "reorder_rules"
    __table_args__ = (
        ForeignKeyConstraint(["warehouse_id", "organization_id"], ["warehouses.id", "warehouses.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "organization_id"], ["products.id", "products.organization_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["variant_id", "organization_id", "product_id"], ["product_variants.id", "product_variants.organization_id", "product_variants.product_id"], ondelete="CASCADE"),
        CheckConstraint("minimum_stock >= 0 AND reorder_level >= 0 AND reorder_quantity >= 0", name="reorder_rule_values_nonnegative"),
        Index("ix_reorder_rules_org_warehouse", "organization_id", "warehouse_id"),
        Index("uq_reorder_rules_simple", "organization_id", "warehouse_id", "product_id", unique=True, postgresql_where=text("variant_id IS NULL")),
        Index("uq_reorder_rules_variant", "organization_id", "warehouse_id", "product_id", "variant_id", unique=True, postgresql_where=text("variant_id IS NOT NULL")),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    variant_id: Mapped[uuid.UUID | None] = mapped_column()
    minimum_stock: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0)
    reorder_level: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0)
    reorder_quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=0)
