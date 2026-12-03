from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models import Invoice, PaymentAllocation, Quotation, SalesOrder, SalesReturn
from app.schemas.sales import AllocationInput, PaymentCreate, ReturnRefundInput, SalesLineInput


def test_sales_models_register_tenant_document_tables():
    assert Quotation.__tablename__ == "quotations"
    assert SalesOrder.__tablename__ == "sales_orders"
    assert Invoice.__tablename__ == "invoices"
    assert PaymentAllocation.__tablename__ == "payment_allocations"
    assert SalesReturn.__tablename__ == "sales_returns"


def test_sales_line_rejects_discount_above_percentage_limit():
    with pytest.raises(ValidationError):
        SalesLineInput(
            product_id=uuid4(),
            quantity=Decimal("1"),
            discount_type="percentage",
            discount_value=Decimal("101"),
        )


def test_payment_methods_are_restricted_to_recordkeeping_choices():
    with pytest.raises(ValidationError):
        PaymentCreate(
            customer_id=uuid4(), amount=Decimal("10"), method="raw_card_number",
            idempotency_key="payment-key-1",
        )


def test_allocation_request_rejects_duplicate_invoice_entries():
    invoice_id = uuid4()
    with pytest.raises(ValidationError):
        AllocationInput(
            idempotency_key="allocation-key-1",
            allocations=[
                {"invoice_id": invoice_id, "amount": "2"},
                {"invoice_id": invoice_id, "amount": "3"},
            ],
        )


def test_refund_method_rejects_unconfigured_method():
    with pytest.raises(ValidationError):
        ReturnRefundInput(idempotency_key="return-refund-1", method="bitcoin")
