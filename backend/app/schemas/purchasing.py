"""Pydantic contracts for purchasing and procurement."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AttachmentInput(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2048)
    content_type: str | None = Field(default=None, max_length=120)


class RequisitionItemInput(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    preferred_supplier_id: UUID | None = None
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    notes: str | None = Field(default=None, max_length=1000)


class RequisitionInput(BaseModel):
    branch_id: UUID | None = None
    preferred_supplier_id: UUID | None = None
    required_date: date | None = None
    notes: str | None = Field(default=None, max_length=10000)
    attachments: list[AttachmentInput] = Field(default_factory=list, max_length=20)
    idempotency_key: str = Field(min_length=8, max_length=90)
    items: list[RequisitionItemInput] = Field(min_length=1, max_length=200)


class RejectInput(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class POLineInput(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit_price: Decimal = Field(ge=0, max_digits=18, decimal_places=6)
    discount_type: str = "none"
    discount_value: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=7, decimal_places=4)
    tax_inclusive: bool = False

    @model_validator(mode="after")
    def validate_discount(self):
        if self.discount_type not in {"none", "percentage", "fixed"}:
            raise ValueError("Discount type must be none, percentage, or fixed")
        if self.discount_type == "percentage" and self.discount_value > 100:
            raise ValueError("Percentage discount cannot exceed 100")
        if self.discount_type == "none" and self.discount_value != 0:
            raise ValueError("A discount value requires a discount type")
        return self


class PurchaseOrderInput(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID
    branch_id: UUID | None = None
    requisition_id: UUID | None = None
    order_date: date | None = None
    expected_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    additional_charges: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    notes: str | None = Field(default=None, max_length=10000)
    terms: str | None = Field(default=None, max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    items: list[POLineInput] = Field(min_length=1, max_length=200)


class POFromRequisitionInput(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID
    branch_id: UUID | None = None
    order_date: date | None = None
    expected_date: date | None = None
    additional_charges: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    notes: str | None = Field(default=None, max_length=10000)
    terms: str | None = Field(default=None, max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    unit_prices: dict[UUID, Decimal] = Field(default_factory=dict)


class ReceiptItemInput(BaseModel):
    purchase_order_item_id: UUID
    received_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    rejected_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    damaged_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    missing_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    location_id: UUID | None = None
    batch_number: str | None = Field(default=None, max_length=80)
    lot_number: str | None = Field(default=None, max_length=80)
    expiry_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_nonempty(self):
        if self.received_quantity + self.rejected_quantity + self.damaged_quantity + self.missing_quantity <= 0:
            raise ValueError("Receipt line must include a quantity")
        return self


class ReceiptInput(BaseModel):
    received_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=10000)
    override_reason: str | None = Field(default=None, max_length=2000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    items: list[ReceiptItemInput] = Field(min_length=1, max_length=200)


class BillItemInput(BaseModel):
    purchase_order_item_id: UUID | None = None
    product_id: UUID
    variant_id: UUID | None = None
    description: str = Field(min_length=1, max_length=240)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit_price: Decimal = Field(ge=0, max_digits=18, decimal_places=6)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=7, decimal_places=4)


class SupplierBillInput(BaseModel):
    purchase_order_id: UUID | None = None
    supplier_id: UUID | None = None
    branch_id: UUID | None = None
    supplier_invoice_number: str = Field(min_length=1, max_length=80)
    supplier_invoice_date: date
    due_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    additional_charges: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    notes: str | None = Field(default=None, max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    items: list[BillItemInput] | None = None


class BillPostInput(BaseModel):
    confirm_duplicate: bool = False


class PaymentAllocationInput(BaseModel):
    supplier_bill_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)


class SupplierPaymentInput(BaseModel):
    supplier_id: UUID
    branch_id: UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    payment_date: date | None = None
    payment_method: str = Field(min_length=1, max_length=40)
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    allocations: list[PaymentAllocationInput] = Field(min_length=1, max_length=200)


class PurchaseReturnItemInput(BaseModel):
    purchase_order_item_id: UUID
    goods_receipt_item_id: UUID | None = None
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    reason: str | None = Field(default=None, max_length=1000)


class PurchaseReturnInput(BaseModel):
    purchase_order_id: UUID
    goods_receipt_id: UUID | None = None
    branch_id: UUID | None = None
    return_date: date | None = None
    credit_note_number: str | None = Field(default=None, max_length=80)
    reason: str | None = Field(default=None, max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    items: list[PurchaseReturnItemInput] = Field(min_length=1, max_length=200)
