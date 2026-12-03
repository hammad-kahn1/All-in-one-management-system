"""Validated API contracts for the product and inventory foundation."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CategoryInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    parent_id: UUID | None = None
    status: str = "active"


class BrandInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    logo_url: HttpUrl | None = None
    status: str = "active"


class UnitInput(BaseModel):
    code: str = Field(min_length=1, max_length=24)
    name: str = Field(min_length=1, max_length=80)
    dimension: str = Field(min_length=1, max_length=32)
    factor_to_base: Decimal = Field(gt=0, max_digits=18, decimal_places=8)
    is_base_unit: bool = False


class ProductInput(BaseModel):
    sku: str | None = Field(default=None, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=240)
    description: str | None = None
    product_type: str = "simple"
    category_id: UUID | None = None
    brand_id: UUID | None = None
    unit_id: UUID
    purchase_price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    selling_price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=7, decimal_places=4)
    minimum_stock: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    reorder_level: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    reorder_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    tags: list[str] = Field(default_factory=list, max_length=50)
    specifications: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_kind(self):
        if self.product_type not in {"simple", "variant_parent"}:
            raise ValueError("Product type must be simple or variant_parent")
        return self


class VariantInput(BaseModel):
    sku: str | None = Field(default=None, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=240)
    attributes: dict[str, Any] = Field(default_factory=dict)
    purchase_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    selling_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)


class WarehouseInput(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    branch_id: UUID | None = None
    manager_user_id: UUID | None = None
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class LocationInput(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=160)
    zone: str | None = None
    aisle: str | None = None
    rack: str | None = None
    shelf: str | None = None
    bin: str | None = None


class StockLine(BaseModel):
    warehouse_id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    location_id: UUID | None = None
    unit_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    notes: str | None = Field(default=None, max_length=1000)


class StockOperation(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=90)
    lines: list[StockLine] = Field(min_length=1, max_length=500)
    reference_type: str | None = Field(default=None, max_length=40)
    reference_id: UUID | None = None


class AdjustmentLine(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    location_id: UUID | None = None
    unit_id: UUID
    counted_quantity: Decimal = Field(ge=0, max_digits=18, decimal_places=4)


class AdjustmentInput(BaseModel):
    warehouse_id: UUID
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    lines: list[AdjustmentLine] = Field(min_length=1, max_length=500)


class TransferLine(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    source_location_id: UUID | None = None
    destination_location_id: UUID | None = None
    unit_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)


class TransferInput(BaseModel):
    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    idempotency_key: str = Field(min_length=8, max_length=90)
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[TransferLine] = Field(min_length=1, max_length=500)


class TransferReceipt(BaseModel):
    item_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    idempotency_key: str = Field(min_length=8, max_length=100)


class ReservationInput(StockLine):
    idempotency_key: str = Field(min_length=8, max_length=100)
    reference_type: str | None = Field(default=None, max_length=40)
    reference_id: UUID | None = None


class ReorderRuleInput(BaseModel):
    warehouse_id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    minimum_stock: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    reorder_level: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    reorder_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)


class ProductResponse(ORMModel):
    id: UUID
    organization_id: UUID
    sku: str
    barcode: str | None
    name: str
    description: str | None
    product_type: str
    category_id: UUID | None
    brand_id: UUID | None
    unit_id: UUID
    purchase_price: Decimal
    selling_price: Decimal
    tax_rate: Decimal
    minimum_stock: Decimal
    reorder_level: Decimal
    reorder_quantity: Decimal
    tags: list[str]
    specifications: dict[str, Any]
    status: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
