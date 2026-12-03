"""Pydantic contracts for sales documents and money operations."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SalesLineInput(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    warehouse_id: UUID | None = None
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    discount_type: str = "none"
    discount_value: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=7, decimal_places=4)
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


class SalesDocumentInput(BaseModel):
    customer_id: UUID
    branch_id: UUID | None = None
    sales_rep_id: UUID | None = None
    document_date: date | None = None
    expiration_date: date | None = None
    due_date: date | None = None
    order_discount_type: str = "none"
    order_discount_value: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    notes: str | None = Field(default=None, max_length=10000)
    terms: str | None = Field(default=None, max_length=10000)
    delivery_address: str | None = Field(default=None, max_length=4000)
    payment_instructions: str | None = Field(default=None, max_length=4000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    lines: list[SalesLineInput] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_order_discount(self):
        if self.order_discount_type not in {"none", "percentage", "fixed"}:
            raise ValueError("Order discount type must be none, percentage, or fixed")
        if self.order_discount_type == "percentage" and self.order_discount_value > 100:
            raise ValueError("Order discount cannot exceed 100 percent")
        return self


class IdempotencyRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=90)


class InvoiceCreate(BaseModel):
    sales_order_id: UUID | None = None
    document: SalesDocumentInput | None = None

    @model_validator(mode="after")
    def require_order_or_document(self):
        if (self.sales_order_id is None) == (self.document is None):
            raise ValueError("Provide exactly one sales_order_id or direct invoice document")
        return self


class PaymentCreate(BaseModel):
    customer_id: UUID
    branch_id: UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    method: str = Field(min_length=1, max_length=32)
    payment_date: date | None = None
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=4000)
    idempotency_key: str = Field(min_length=8, max_length=90)

    @model_validator(mode="after")
    def validate_method(self):
        if self.method not in {"cash", "bank_transfer", "card", "cheque", "other"}:
            raise ValueError("Unsupported payment method")
        return self


class AllocationLine(BaseModel):
    invoice_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)


class AllocationInput(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=90)
    allocations: list[AllocationLine] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique_invoices(self):
        invoice_ids = [line.invoice_id for line in self.allocations]
        if len(invoice_ids) != len(set(invoice_ids)):
            raise ValueError("Each invoice may appear only once in an allocation request")
        return self


class FulfillmentLine(BaseModel):
    sales_order_item_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)


class FulfillmentInput(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=90)
    items: list[FulfillmentLine] = Field(min_length=1, max_length=500)


class CreditNoteCreate(BaseModel):
    invoice_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    reason: str = Field(min_length=1, max_length=1000)
    description: str = Field(min_length=1, max_length=240)


class PaymentRefundInput(BaseModel):
    invoice_id: UUID | None = None
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    method: str = Field(min_length=1, max_length=32)
    reference: str | None = Field(default=None, max_length=120)
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=90)

    @model_validator(mode="after")
    def validate_method(self):
        if self.method not in {"cash", "bank_transfer", "card", "cheque", "other"}:
            raise ValueError("Unsupported refund method")
        return self


class ReturnLineInput(BaseModel):
    invoice_item_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    condition: str = "damaged"
    restock_quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    restock_warehouse_id: UUID | None = None

    @model_validator(mode="after")
    def validate_restock(self):
        if self.restock_quantity > self.quantity:
            raise ValueError("Restock quantity cannot exceed returned quantity")
        if self.condition not in {"sellable", "damaged", "non_resalable"}:
            raise ValueError("Invalid returned item condition")
        if self.restock_quantity > 0 and self.restock_warehouse_id is None:
            raise ValueError("A restock warehouse is required for sellable quantity")
        if self.condition != "sellable" and self.restock_quantity > 0:
            raise ValueError("Damaged or non-resalable goods cannot be restocked")
        return self


class SalesReturnCreate(BaseModel):
    invoice_id: UUID
    branch_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=90)
    lines: list[ReturnLineInput] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique_invoice_items(self):
        item_ids = [line.invoice_item_id for line in self.lines]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("Each invoice item may appear only once in a return")
        return self


class ReturnRefundInput(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=90)
    method: str = Field(min_length=1, max_length=32)
    reference: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_method(self):
        if self.method not in {"cash", "bank_transfer", "card", "cheque", "other"}:
            raise ValueError("Unsupported refund method")
        return self
