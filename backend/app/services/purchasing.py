"""Purchasing domain helpers: numbering, pricing, status transitions, accounting hooks."""

from datetime import UTC, date, datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Branch, Organization, Product, ProductVariant, PurchaseOrder, PurchaseOrderItem,
    PurchaseSequence, Supplier, SupplierBill, SupplierBillItem, UnitOfMeasure, Warehouse,
)
from app.models.purchasing import (
    GoodsReceipt, GoodsReceiptItem, PurchaseRequisition, PurchaseReturn, PurchaseReturnItem,
    SupplierPayment, SupplierPaymentAllocation,
)

CENT = Decimal("0.01")
QTY_CENT = Decimal("0.0001")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def qty(value: Decimal) -> Decimal:
    return value.quantize(QTY_CENT, rounding=ROUND_HALF_UP)


async def lock_org(session: AsyncSession, organization_id: UUID) -> Organization:
    org = await session.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
    if org is None:
        raise HTTPException(404, "Organization not found")
    return org


async def next_number(session: AsyncSession, *, organization_id: UUID, branch_id: UUID | None, document_type: str, prefix: str) -> str:
    await lock_org(session, organization_id)
    stmt = select(PurchaseSequence).where(
        PurchaseSequence.organization_id == organization_id,
        PurchaseSequence.document_type == document_type,
    )
    stmt = stmt.where(PurchaseSequence.branch_id.is_(None) if branch_id is None else PurchaseSequence.branch_id == branch_id).with_for_update()
    seq = await session.scalar(stmt)
    if seq is None:
        seq = PurchaseSequence(organization_id=organization_id, branch_id=branch_id, document_type=document_type, prefix=prefix, next_number=1)
        session.add(seq)
        await session.flush()
    value = f"{seq.prefix}-{seq.next_number:06d}"
    seq.next_number += 1
    return value


def ensure_branch_scope(tenant_branch_id: UUID | None, branch_id: UUID | None) -> None:
    if tenant_branch_id is not None and tenant_branch_id != branch_id:
        raise HTTPException(403, "This operation is outside your branch scope")


async def validate_branch(session: AsyncSession, organization_id: UUID, branch_id: UUID | None) -> None:
    if branch_id is None:
        return
    exists = await session.scalar(select(Branch.id).where(Branch.id == branch_id, Branch.organization_id == organization_id, Branch.is_active.is_(True)))
    if exists is None:
        raise HTTPException(422, "Branch is invalid for this organization")


async def get_supplier(session: AsyncSession, organization_id: UUID, supplier_id: UUID) -> Supplier:
    supplier = await session.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == organization_id, Supplier.archived_at.is_(None), Supplier.status == "active"))
    if supplier is None:
        raise HTTPException(404, "Active supplier not found")
    return supplier


async def get_warehouse(session: AsyncSession, organization_id: UUID, warehouse_id: UUID, branch_id: UUID | None) -> Warehouse:
    warehouse = await session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == organization_id, Warehouse.is_active.is_(True), Warehouse.archived_at.is_(None)))
    if warehouse is None or (branch_id and warehouse.branch_id not in {None, branch_id}):
        raise HTTPException(422, "Warehouse is not available to this branch")
    return warehouse


async def price_po_lines(session: AsyncSession, organization_id: UUID, lines, additional_charges: Decimal):
    subtotal = Decimal("0")
    discount_total = Decimal("0")
    tax_total = Decimal("0")
    priced = []
    for line in lines:
        product = await session.scalar(select(Product).where(Product.id == line.product_id, Product.organization_id == organization_id, Product.status == "active", Product.archived_at.is_(None)))
        if product is None:
            raise HTTPException(422, "A product is unavailable in this organization")
        variant = None
        if line.variant_id:
            variant = await session.scalar(select(ProductVariant).where(ProductVariant.id == line.variant_id, ProductVariant.product_id == product.id, ProductVariant.organization_id == organization_id, ProductVariant.status == "active", ProductVariant.archived_at.is_(None)))
            if variant is None:
                raise HTTPException(422, "Product variant does not belong to the selected product")
        unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == organization_id, UnitOfMeasure.status == "active"))
        if unit is None:
            raise HTTPException(422, "Product unit is not configured")
        gross = money(line.quantity * line.unit_price)
        if line.discount_type == "percentage":
            discount = money(gross * line.discount_value / Decimal("100"))
        elif line.discount_type == "fixed":
            discount = money(line.discount_value)
        else:
            discount = Decimal("0.00")
        if discount > gross:
            raise HTTPException(422, "Line discount cannot exceed the line amount")
        discounted = gross - discount
        net = money(discounted / (Decimal("1") + line.tax_rate / Decimal("100"))) if line.tax_inclusive else discounted
        tax = money(net * line.tax_rate / Decimal("100"))
        line_total = money(net + tax)
        subtotal += net
        discount_total += discount
        tax_total += tax
        priced.append({
            "product_id": product.id,
            "variant_id": variant.id if variant else None,
            "unit_id": unit.id,
            "sku_snapshot": variant.sku if variant else product.sku,
            "product_name_snapshot": f"{product.name} / {variant.name}" if variant else product.name,
            "unit_code_snapshot": unit.code,
            "quantity": line.quantity,
            "unit_price": line.unit_price,
            "discount_type": line.discount_type,
            "discount_value": line.discount_value,
            "discount_amount": discount,
            "tax_rate": line.tax_rate,
            "tax_inclusive": line.tax_inclusive,
            "tax_amount": tax,
            "line_subtotal": net,
            "line_total": line_total,
        })
    grand = money(subtotal + tax_total + money(additional_charges))
    return {
        "subtotal": money(subtotal),
        "discount_total": money(discount_total),
        "tax_total": money(tax_total),
        "additional_charges": money(additional_charges),
        "grand_total": grand,
    }, priced


async def refresh_po_status(session: AsyncSession, po: PurchaseOrder) -> None:
    items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id, PurchaseOrderItem.organization_id == po.organization_id))).all())
    if po.status == "cancelled":
        return
    if all(i.received_quantity + i.rejected_quantity >= i.quantity for i in items):
        po.status = "received"
    elif any(i.received_quantity + i.rejected_quantity > 0 for i in items):
        po.status = "partially_received"


async def refresh_bill_status(session: AsyncSession, bill: SupplierBill) -> None:
    if bill.status in {"cancelled", "draft"}:
        return
    paid = await session.scalar(select(func.coalesce(func.sum(SupplierPaymentAllocation.amount), 0)).select_from(SupplierPaymentAllocation).join(SupplierPayment, SupplierPayment.id == SupplierPaymentAllocation.supplier_payment_id).where(SupplierPaymentAllocation.organization_id == bill.organization_id, SupplierPaymentAllocation.supplier_bill_id == bill.id, SupplierPayment.status == "posted")) or Decimal("0")
    bill.paid_amount = money(paid)
    if bill.paid_amount >= bill.grand_total:
        bill.status = "paid"
    elif bill.paid_amount > 0:
        bill.status = "partially_paid"
    elif bill.due_date and bill.due_date < date.today():
        bill.status = "overdue"
    else:
        bill.status = "posted"


def record_payable_posting(session: AsyncSession, *, organization_id: UUID, entity_type: str, entity_id: UUID, amount: Decimal, direction: str, details: dict):
    # Accounting integration hook: persist auditable payable event in audit logs/metadata consumers;
    # existing codebase has no dedicated journal tables, so we keep a single integration point.
    from app.models import AuditLog
    session.add(AuditLog(
        organization_id=organization_id, user_id=details.get("user_id"), action=f"accounting.payable.{direction}",
        entity_type=entity_type, entity_id=entity_id,
        event_metadata={"amount": str(money(amount)), "currency": details.get("currency"), **{k: v for k, v in details.items() if k != "user_id"}},
    ))
