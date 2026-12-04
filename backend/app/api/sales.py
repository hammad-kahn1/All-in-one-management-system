"""Tenant- and branch-scoped quotations, orders, invoicing and collections."""

import csv
import io
import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.auth.email import send_sales_document_email
from app.core.config import settings
from app.core.database import get_session
from app.models import (
    Branch, CreditNote, CreditNoteItem, Customer, Invoice, InvoiceItem, Organization,
    Payment, PaymentAllocation, Product, ProductVariant, Quotation, QuotationItem,
    Refund, SalesOrder, SalesOrderItem, SalesReturn, SalesReturnItem, SalesSequence,
    StockBalance, StockMovement, StockReservation, UnitOfMeasure, Warehouse,
)
from app.schemas.sales import (
    AllocationInput, CreditNoteCreate, FulfillmentInput, IdempotencyRequest, InvoiceCreate, PaymentCreate,
    PaymentRefundInput, ReturnRefundInput, SalesDocumentInput, SalesReturnCreate,
)
from app.services.inventory import post_movement
from app.services.accounting import auto_post_customer_payment, auto_post_sales_invoice

logger = logging.getLogger(__name__)
router = APIRouter(tags=["sales and invoicing"])
CENT = Decimal("0.01")
PREFIXES = {"quotation": "QUO", "sales_order": "SO", "invoice": "INV", "credit_note": "CN", "payment": "PAY", "sales_return": "RET"}


def sales_permission(permission: str):
    return require_permission(permission)


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _branch_check(tenant: TenantAuthorizationContext, branch_id: uuid.UUID | None) -> None:
    if tenant.branch_id is not None and tenant.branch_id != branch_id:
        raise HTTPException(403, "This operation is outside your branch scope")


async def _lock_organization(session: AsyncSession, organization_id: uuid.UUID) -> Organization:
    organization = await session.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
    if organization is None:
        raise HTTPException(404, "Organization not found")
    return organization


async def _number(session: AsyncSession, organization_id: uuid.UUID, branch_id: uuid.UUID | None, kind: str) -> str:
    await _lock_organization(session, organization_id)
    statement = select(SalesSequence).where(SalesSequence.organization_id == organization_id, SalesSequence.document_type == kind)
    statement = statement.where(SalesSequence.branch_id.is_(None) if branch_id is None else SalesSequence.branch_id == branch_id).with_for_update()
    sequence = await session.scalar(statement)
    if sequence is None:
        prefix = PREFIXES[kind]
        if branch_id is not None:
            branch_code = await session.scalar(select(Branch.code).where(
                Branch.id == branch_id, Branch.organization_id == organization_id
            ))
            suffix = "".join(character for character in (branch_code or "") if character.isalnum())[:8]
            if suffix:
                prefix = f"{prefix}-{suffix}"
        sequence = SalesSequence(organization_id=organization_id, branch_id=branch_id, document_type=kind, prefix=prefix, next_number=1)
        session.add(sequence)
        await session.flush()
    number = f"{sequence.prefix}-{sequence.next_number:06d}"
    sequence.next_number += 1
    return number


async def _customer(session: AsyncSession, organization_id: uuid.UUID, customer_id: uuid.UUID) -> Customer:
    customer = await session.scalar(select(Customer).where(Customer.id == customer_id, Customer.organization_id == organization_id, Customer.archived_at.is_(None), Customer.status == "active"))
    if customer is None:
        raise HTTPException(404, "Active customer not found")
    return customer


async def _validate_branch(session: AsyncSession, organization_id: uuid.UUID, branch_id: uuid.UUID | None) -> None:
    if branch_id is not None and await session.scalar(select(Branch.id).where(Branch.id == branch_id, Branch.organization_id == organization_id, Branch.is_active.is_(True))) is None:
        raise HTTPException(422, "Branch does not belong to this organization")


async def _price_document(session: AsyncSession, organization_id: uuid.UUID, payload: SalesDocumentInput) -> tuple[dict[str, Decimal], list[dict[str, Any]]]:
    customer = await _customer(session, organization_id, payload.customer_id)
    prelim: list[dict[str, Any]] = []
    net_before_order_discount = Decimal("0")
    discounts = Decimal("0")
    for line in payload.lines:
        product = await session.scalar(select(Product).where(Product.id == line.product_id, Product.organization_id == organization_id, Product.status == "active", Product.archived_at.is_(None)))
        if product is None:
            raise HTTPException(422, "A product is unavailable in this organization")
        variant = None
        if line.variant_id:
            variant = await session.scalar(select(ProductVariant).where(ProductVariant.id == line.variant_id, ProductVariant.organization_id == organization_id, ProductVariant.product_id == product.id, ProductVariant.status == "active", ProductVariant.archived_at.is_(None)))
            if variant is None:
                raise HTTPException(422, "Product variant does not belong to the selected product")
        unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == organization_id))
        if unit is None:
            raise HTTPException(422, "Product unit is not configured")
        unit_price = line.unit_price
        if unit_price is None:
            unit_price = (variant.selling_price if variant and variant.selling_price is not None else product.selling_price)
        tax_rate = line.tax_rate if line.tax_rate is not None else product.tax_rate
        gross = _round(line.quantity * unit_price)
        if line.discount_type == "percentage":
            line_discount = _round(gross * line.discount_value / Decimal("100"))
        elif line.discount_type == "fixed":
            line_discount = _round(line.discount_value)
        else:
            line_discount = Decimal("0.00")
        if line_discount > gross:
            raise HTTPException(422, "Line discount cannot exceed the line amount")
        discounted = gross - line_discount
        net_before = _round(discounted / (Decimal("1") + tax_rate / Decimal("100"))) if line.tax_inclusive else discounted
        net_before_order_discount += net_before
        discounts += line_discount
        prelim.append({"input": line, "product": product, "variant": variant, "unit": unit, "unit_price": unit_price, "tax_rate": tax_rate, "gross": gross, "line_discount": line_discount, "net_before": net_before})

    subtotal = _round(net_before_order_discount)
    if payload.order_discount_type == "percentage":
        order_discount = _round(subtotal * payload.order_discount_value / Decimal("100"))
    elif payload.order_discount_type == "fixed":
        order_discount = _round(payload.order_discount_value)
    else:
        order_discount = Decimal("0.00")
    if order_discount > subtotal:
        raise HTTPException(422, "Order discount cannot exceed the subtotal")

    items: list[dict[str, Any]] = []
    remaining_discount = order_discount
    tax_total = Decimal("0")
    grand_total = Decimal("0")
    for index, row in enumerate(prelim):
        allocated = (order_discount - remaining_discount) if index == len(prelim)-1 else (_round(order_discount * row["net_before"] / subtotal) if subtotal else Decimal("0"))
        if index != len(prelim)-1:
            allocated = min(allocated, remaining_discount)
        remaining_discount -= allocated
        net = max(Decimal("0"), row["net_before"] - allocated)
        tax = _round(net * row["tax_rate"] / Decimal("100"))
        total = net + tax
        tax_total += tax
        grand_total += total
        product = row["product"]
        variant = row["variant"]
        line = row["input"]
        items.append({
            "product_id": product.id, "variant_id": variant.id if variant else None,
            "sku_snapshot": variant.sku if variant else product.sku,
            "product_name_snapshot": product.name + (f" / {variant.name}" if variant else ""),
            "unit_id": product.unit_id, "unit_code_snapshot": row["unit"].code,
            "quantity": line.quantity, "unit_price": row["unit_price"],
            "discount_type": line.discount_type, "discount_value": line.discount_value,
            "discount_amount": row["line_discount"] + allocated,
            "tax_rate": row["tax_rate"], "tax_inclusive": line.tax_inclusive,
            "tax_amount": tax, "line_subtotal": net, "line_total": total,
            "warehouse_id": line.warehouse_id,
        })
    return ({"subtotal": subtotal, "discount_total": discounts + order_discount, "tax_total": _round(tax_total), "grand_total": _round(grand_total)}, items)


def _quote_item_values(item: QuotationItem) -> dict[str, Any]:
    return {key: getattr(item, key) for key in ("product_id", "variant_id", "sku_snapshot", "product_name_snapshot", "unit_id", "unit_code_snapshot", "quantity", "unit_price", "discount_type", "discount_value", "discount_amount", "tax_rate", "tax_inclusive", "tax_amount", "line_subtotal", "line_total")}


async def _commit(session: AsyncSession):
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "Conflicting sales document or idempotency key") from None


async def _quote_with_items(session: AsyncSession, organization_id: uuid.UUID, quote_id: uuid.UUID):
    quote = await session.scalar(select(Quotation).where(Quotation.id == quote_id, Quotation.organization_id == organization_id))
    if quote is None:
        raise HTTPException(404, "Quotation not found")
    items = list((await session.scalars(select(QuotationItem).where(QuotationItem.quotation_id == quote_id, QuotationItem.organization_id == organization_id))).all())
    return quote, items


@router.get("/api/v1/quotations")
async def list_quotations(organization_id: uuid.UUID = Query(), status_filter: str | None = Query(None, alias="status"), search: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), branch_id: uuid.UUID | None = None, tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id)
    query = select(Quotation).where(Quotation.organization_id == tenant.organization_id)
    scope = tenant.branch_id or branch_id
    if scope: query = query.where(Quotation.branch_id == scope)
    if status_filter: query = query.where(Quotation.status == status_filter)
    if search: query = query.where(or_(Quotation.number.ilike(f"%{search}%"), Quotation.customer_name_snapshot.ilike(f"%{search}%")))
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list((await session.scalars(query.order_by(Quotation.created_at.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/quotations", status_code=201)
async def create_quotation(payload: SalesDocumentInput, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.create")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, payload.branch_id)
    prior = await session.scalar(select(Quotation).where(Quotation.organization_id == tenant.organization_id, Quotation.idempotency_key == payload.idempotency_key))
    if prior: return {"quotation": prior, "items": list((await session.scalars(select(QuotationItem).where(QuotationItem.quotation_id == prior.id))).all())}
    await _validate_branch(session, tenant.organization_id, payload.branch_id)
    customer = await _customer(session, tenant.organization_id, payload.customer_id)
    totals, lines = await _price_document(session, tenant.organization_id, payload)
    number = await _number(session, tenant.organization_id, payload.branch_id, "quotation")
    quote = Quotation(organization_id=tenant.organization_id, branch_id=payload.branch_id, customer_id=customer.id, sales_rep_id=payload.sales_rep_id or tenant.auth.user.id, number=number, idempotency_key=payload.idempotency_key, status="draft", issue_date=payload.document_date or date.today(), expiration_date=payload.expiration_date, currency=customer.currency, **totals, notes=payload.notes, terms=payload.terms, delivery_address=payload.delivery_address, customer_name_snapshot=customer.company_name or customer.full_name or customer.code, customer_email_snapshot=customer.email, created_by=tenant.auth.user.id)
    session.add(quote); await session.flush()
    for item in lines:
        item.pop("warehouse_id", None)
        session.add(QuotationItem(organization_id=tenant.organization_id, quotation_id=quote.id, **item))
    await session.flush(); await _commit(session)
    return {"quotation": quote, "items": list((await session.scalars(select(QuotationItem).where(QuotationItem.quotation_id == quote.id))).all())}


@router.get("/api/v1/quotations/{quotation_id}")
async def get_quotation(quotation_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.read")), session: AsyncSession = Depends(get_session)):
    quote, items = await _quote_with_items(session, tenant.organization_id, quotation_id)
    _branch_check(tenant, quote.branch_id)
    return {"quotation": quote, "items": items}


@router.put("/api/v1/quotations/{quotation_id}")
async def update_quotation(quotation_id: uuid.UUID, payload: SalesDocumentInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.update")), session: AsyncSession = Depends(get_session)):
    quote, old_items = await _quote_with_items(session, tenant.organization_id, quotation_id)
    _branch_check(tenant, quote.branch_id)
    if quote.status != "draft": raise HTTPException(409, "Only draft quotations can be edited")
    _branch_check(tenant, payload.branch_id)
    customer = await _customer(session, tenant.organization_id, payload.customer_id)
    totals, lines = await _price_document(session, tenant.organization_id, payload)
    quote.customer_id = customer.id; quote.branch_id = payload.branch_id; quote.sales_rep_id = payload.sales_rep_id or tenant.auth.user.id
    quote.issue_date = payload.document_date or date.today(); quote.expiration_date = payload.expiration_date
    quote.currency = customer.currency; quote.customer_name_snapshot = customer.company_name or customer.full_name or customer.code
    quote.customer_email_snapshot = customer.email; quote.notes = payload.notes; quote.terms = payload.terms; quote.delivery_address = payload.delivery_address
    for key, value in totals.items(): setattr(quote, key, value)
    for old in old_items: await session.delete(old)
    await session.flush()
    for item in lines:
        item.pop("warehouse_id", None); session.add(QuotationItem(organization_id=tenant.organization_id, quotation_id=quote.id, **item))
    await _commit(session); return {"quotation": quote, "items": list((await session.scalars(select(QuotationItem).where(QuotationItem.quotation_id == quote.id))).all())}


@router.post("/api/v1/quotations/{quotation_id}/send")
async def send_quotation(quotation_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.send")), session: AsyncSession = Depends(get_session)):
    quote, _ = await _quote_with_items(session, tenant.organization_id, quotation_id); _branch_check(tenant, quote.branch_id)
    if quote.status != "draft": raise HTTPException(409, "Only draft quotations may be sent")
    if not quote.customer_email_snapshot: raise HTTPException(422, "The customer has no email address")
    try:
        await send_sales_document_email(quote.customer_email_snapshot, f"Quotation {quote.number}", f"Your quotation {quote.number} totals {quote.currency} {quote.grand_total}. It expires {quote.expiration_date or 'on acceptance'}. Sign in to BizFlow ERP to review the details.")
    except RuntimeError as exc: raise HTTPException(502, str(exc)) from None
    quote.status = "sent"; quote.sent_at = datetime.now(UTC); await _commit(session); return quote


@router.post("/api/v1/quotations/{quotation_id}/accept")
async def accept_quotation(quotation_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.approve")), session: AsyncSession = Depends(get_session)):
    quote, _ = await _quote_with_items(session, tenant.organization_id, quotation_id); _branch_check(tenant, quote.branch_id)
    if quote.status != "sent": raise HTTPException(409, "Only sent quotations may be accepted")
    if quote.expiration_date and quote.expiration_date < date.today(): quote.status = "expired"; await _commit(session); raise HTTPException(409, "Quotation has expired")
    quote.status = "accepted"; quote.accepted_at = datetime.now(UTC); await _commit(session); return quote


@router.post("/api/v1/quotations/{quotation_id}/reject")
async def reject_quotation(quotation_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.approve")), session: AsyncSession = Depends(get_session)):
    quote, _ = await _quote_with_items(session, tenant.organization_id, quotation_id); _branch_check(tenant, quote.branch_id)
    if quote.status not in {"sent", "accepted"}: raise HTTPException(409, "Quotation cannot be rejected in its current state")
    quote.status = "rejected"; await _commit(session); return quote


@router.post("/api/v1/quotations/{quotation_id}/duplicate", status_code=201)
async def duplicate_quotation(quotation_id: uuid.UUID, payload: IdempotencyRequest, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.create")), session: AsyncSession = Depends(get_session)):
    source, source_items = await _quote_with_items(session, tenant.organization_id, quotation_id)
    _branch_check(tenant, source.branch_id)
    prior = await session.scalar(select(Quotation).where(Quotation.organization_id == tenant.organization_id, Quotation.idempotency_key == payload.idempotency_key))
    if prior:
        return {"quotation": prior, "items": list((await session.scalars(select(QuotationItem).where(QuotationItem.quotation_id == prior.id, QuotationItem.organization_id == tenant.organization_id))).all())}
    duplicate = Quotation(
        organization_id=tenant.organization_id, branch_id=source.branch_id, customer_id=source.customer_id,
        sales_rep_id=source.sales_rep_id, number=await _number(session, tenant.organization_id, source.branch_id, "quotation"),
        idempotency_key=payload.idempotency_key, status="draft", issue_date=date.today(), expiration_date=source.expiration_date,
        currency=source.currency, subtotal=source.subtotal, discount_total=source.discount_total,
        tax_total=source.tax_total, grand_total=source.grand_total, notes=source.notes, terms=source.terms,
        delivery_address=source.delivery_address, customer_name_snapshot=source.customer_name_snapshot,
        customer_email_snapshot=source.customer_email_snapshot, created_by=tenant.auth.user.id,
    )
    session.add(duplicate); await session.flush()
    for item in source_items:
        session.add(QuotationItem(organization_id=tenant.organization_id, quotation_id=duplicate.id, **_quote_item_values(item)))
    await session.flush(); await _commit(session)
    return {"quotation": duplicate, "items": list((await session.scalars(select(QuotationItem).where(QuotationItem.quotation_id == duplicate.id, QuotationItem.organization_id == tenant.organization_id))).all())}


async def _default_warehouse(session: AsyncSession, organization_id: uuid.UUID, branch_id: uuid.UUID | None) -> Warehouse:
    query = select(Warehouse).where(Warehouse.organization_id == organization_id, Warehouse.is_active.is_(True), Warehouse.archived_at.is_(None))
    rows = list((await session.scalars(query.order_by(Warehouse.created_at))).all())
    if branch_id:
        rows = [w for w in rows if w.branch_id in {None, branch_id}]
    if len(rows) != 1:
        raise HTTPException(422, "Choose a warehouse on each sales order line; no unambiguous default warehouse exists")
    return rows[0]


async def _create_order_from_quote(session, quote: Quotation, quote_items: list[QuotationItem], tenant: TenantAuthorizationContext, key: str) -> SalesOrder:
    default_warehouse = await _default_warehouse(session, tenant.organization_id, quote.branch_id)
    number = await _number(session, tenant.organization_id, quote.branch_id, "sales_order")
    order = SalesOrder(organization_id=tenant.organization_id, branch_id=quote.branch_id, customer_id=quote.customer_id, quotation_id=quote.id, sales_rep_id=quote.sales_rep_id, number=number, idempotency_key=key, status="draft", order_date=date.today(), currency=quote.currency, subtotal=quote.subtotal, discount_total=quote.discount_total, tax_total=quote.tax_total, grand_total=quote.grand_total, delivery_address=quote.delivery_address, notes=quote.notes, terms=quote.terms, customer_name_snapshot=quote.customer_name_snapshot, created_by=tenant.auth.user.id)
    session.add(order); await session.flush()
    for item in quote_items:
        session.add(SalesOrderItem(organization_id=tenant.organization_id, sales_order_id=order.id, **_quote_item_values(item), fulfilled_quantity=0, warehouse_id=default_warehouse.id))
    await session.flush()
    quote.status = "converted"; quote.converted_order_id = order.id
    return order


@router.post("/api/v1/quotations/{quotation_id}/convert", status_code=201)
async def convert_quotation(quotation_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.create")), session: AsyncSession = Depends(get_session)):
    quote, items = await _quote_with_items(session, tenant.organization_id, quotation_id); _branch_check(tenant, quote.branch_id)
    if quote.status == "converted":
        order = await session.scalar(select(SalesOrder).where(SalesOrder.quotation_id == quote.id, SalesOrder.organization_id == tenant.organization_id))
        return {"order": order, "items": list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id))).all())}
    if quote.status != "accepted": raise HTTPException(409, "Accept the quotation before converting it")
    order = await _create_order_from_quote(session, quote, items, tenant, f"quote:{quote.id}")
    await _commit(session); return {"order": order, "items": list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id))).all())}


@router.get("/api/v1/sales-orders")
async def list_sales_orders(organization_id: uuid.UUID = Query(), status_filter: str | None = Query(None, alias="status"), branch_id: uuid.UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id); query = select(SalesOrder).where(SalesOrder.organization_id == tenant.organization_id)
    scope = tenant.branch_id or branch_id
    if scope: query = query.where(SalesOrder.branch_id == scope)
    if status_filter: query = query.where(SalesOrder.status == status_filter)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return {"items": list((await session.scalars(query.order_by(SalesOrder.created_at.desc()).offset(offset).limit(limit))).all()), "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/sales-orders", status_code=201)
async def create_sales_order(payload: SalesDocumentInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.create")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, payload.branch_id); prior = await session.scalar(select(SalesOrder).where(SalesOrder.organization_id == tenant.organization_id, SalesOrder.idempotency_key == payload.idempotency_key))
    if prior: return {"order": prior, "items": list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == prior.id))).all())}
    await _validate_branch(session, tenant.organization_id, payload.branch_id)
    customer = await _customer(session, tenant.organization_id, payload.customer_id)
    totals, lines = await _price_document(session, tenant.organization_id, payload)
    number = await _number(session, tenant.organization_id, payload.branch_id, "sales_order")
    order = SalesOrder(organization_id=tenant.organization_id, branch_id=payload.branch_id, customer_id=customer.id, sales_rep_id=payload.sales_rep_id or tenant.auth.user.id, number=number, idempotency_key=payload.idempotency_key, status="draft", order_date=payload.document_date or date.today(), currency=customer.currency, **totals, delivery_address=payload.delivery_address, notes=payload.notes, terms=payload.terms, customer_name_snapshot=customer.company_name or customer.full_name or customer.code, created_by=tenant.auth.user.id)
    session.add(order); await session.flush()
    for item in lines:
        warehouse_id = item.pop("warehouse_id")
        if warehouse_id is None:
            warehouse_id = (await _default_warehouse(session, tenant.organization_id, payload.branch_id)).id
        else:
            warehouse = await session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == tenant.organization_id, Warehouse.is_active.is_(True)))
            if warehouse is None or (payload.branch_id and warehouse.branch_id not in {None, payload.branch_id}): raise HTTPException(422, "Order warehouse is not available to this branch")
        session.add(SalesOrderItem(organization_id=tenant.organization_id, sales_order_id=order.id, fulfilled_quantity=0, warehouse_id=warehouse_id, **item))
    await session.flush(); await _commit(session)
    return {"order": order, "items": list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id))).all())}


@router.get("/api/v1/sales-orders/{order_id}")
async def get_sales_order(order_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.read")), session: AsyncSession = Depends(get_session)):
    order = await session.scalar(select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.organization_id == tenant.organization_id))
    if order is None: raise HTTPException(404, "Sales order not found")
    _branch_check(tenant, order.branch_id)
    return {"order": order, "items": list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id, SalesOrderItem.organization_id == tenant.organization_id))).all())}


@router.put("/api/v1/sales-orders/{order_id}")
async def update_sales_order(order_id: uuid.UUID, payload: SalesDocumentInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.update")), session: AsyncSession = Depends(get_session)):
    order = await session.scalar(select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.organization_id == tenant.organization_id).with_for_update())
    if order is None: raise HTTPException(404, "Sales order not found")
    _branch_check(tenant, order.branch_id)
    if order.status != "draft": raise HTTPException(409, "Only draft orders may be changed")
    _branch_check(tenant, payload.branch_id)
    await _validate_branch(session, tenant.organization_id, payload.branch_id)
    customer = await _customer(session, tenant.organization_id, payload.customer_id); totals, lines = await _price_document(session, tenant.organization_id, payload)
    for key in ("customer_id", "branch_id", "sales_rep_id", "order_date", "currency", "delivery_address", "notes", "terms"):
        value = getattr(payload, "document_date") if key == "order_date" else (customer.currency if key == "currency" else getattr(payload, key, None))
        if key == "customer_id": value = customer.id
        if key == "sales_rep_id": value = payload.sales_rep_id or tenant.auth.user.id
        setattr(order, key, value)
    order.customer_name_snapshot = customer.company_name or customer.full_name or customer.code
    for key, value in totals.items(): setattr(order, key, value)
    old_items = list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order_id))).all())
    for old in old_items: await session.delete(old)
    await session.flush()
    for item in lines:
        warehouse_id = item.pop("warehouse_id")
        if warehouse_id is None: warehouse_id = (await _default_warehouse(session, tenant.organization_id, payload.branch_id)).id
        else:
            warehouse = await session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == tenant.organization_id, Warehouse.is_active.is_(True)))
            if warehouse is None or (payload.branch_id and warehouse.branch_id not in {None, payload.branch_id}):
                raise HTTPException(422, "Order warehouse is not available to this branch")
        session.add(SalesOrderItem(organization_id=tenant.organization_id, sales_order_id=order.id, fulfilled_quantity=0, warehouse_id=warehouse_id, **item))
    await _commit(session); return {"order": order, "items": list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id))).all())}


@router.post("/api/v1/sales-orders/{order_id}/confirm")
async def confirm_sales_order(order_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.confirm")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    order = await session.scalar(select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.organization_id == tenant.organization_id).with_for_update())
    if order is None: raise HTTPException(404, "Sales order not found")
    _branch_check(tenant, order.branch_id)
    if order.status != "draft": raise HTTPException(409, "Only draft orders may be confirmed")
    items = list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order_id).order_by(SalesOrderItem.id))).all())
    for item in items:
        if item.warehouse_id is None: raise HTTPException(422, "A warehouse is required for every order item")
        warehouse = await session.scalar(select(Warehouse).where(Warehouse.id == item.warehouse_id, Warehouse.organization_id == tenant.organization_id, Warehouse.is_active.is_(True)))
        if warehouse is None or (order.branch_id and warehouse.branch_id not in {None, order.branch_id}): raise HTTPException(422, "Order warehouse is not active for this branch")
        key = f"sales-order:{order.id}:reserve:{item.id}"
        movement = await post_movement(session, organization_id=tenant.organization_id, warehouse_id=item.warehouse_id, product_id=item.product_id, variant_id=item.variant_id, location_id=None, unit_id=item.unit_id, quantity=item.quantity, movement_type="reservation", idempotency_key=key, user_id=tenant.auth.user.id, reserved_sign=1, reference_type="sales_order_item", reference_id=item.id)
        session.add(StockReservation(organization_id=tenant.organization_id, warehouse_id=item.warehouse_id, product_id=item.product_id, variant_id=item.variant_id, unit_id=item.unit_id, quantity=item.quantity, base_quantity=movement.base_quantity, idempotency_key=key, reference_type="sales_order_item", reference_id=item.id))
    order.status = "confirmed"; order.confirmed_at = datetime.now(UTC); await _commit(session); return order


@router.post("/api/v1/sales-orders/{order_id}/fulfill")
async def fulfill_sales_order(order_id: uuid.UUID, body: FulfillmentInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.fulfill")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    order = await session.scalar(select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.organization_id == tenant.organization_id).with_for_update())
    if order is None: raise HTTPException(404, "Sales order not found")
    _branch_check(tenant, order.branch_id)
    if order.status not in {"confirmed", "partially_fulfilled"}: raise HTTPException(409, "Order is not ready for fulfillment")
    fulfilled_items = []
    for line in body.items:
        item = await session.scalar(select(SalesOrderItem).where(SalesOrderItem.id == line.sales_order_item_id, SalesOrderItem.sales_order_id == order.id, SalesOrderItem.organization_id == tenant.organization_id).with_for_update())
        if item is None: raise HTTPException(404, "Sales order item not found")
        if item.fulfilled_quantity + line.quantity > item.quantity: raise HTTPException(409, "Fulfillment exceeds the remaining order quantity")
        reservation = await session.scalar(select(StockReservation).where(StockReservation.organization_id == tenant.organization_id, StockReservation.reference_type == "sales_order_item", StockReservation.reference_id == item.id, StockReservation.status == "active").with_for_update())
        if reservation is None or reservation.quantity - reservation.released_quantity < line.quantity: raise HTTPException(409, "The order does not have enough reserved stock")
        await post_movement(session, organization_id=tenant.organization_id, warehouse_id=item.warehouse_id, product_id=item.product_id, variant_id=item.variant_id, location_id=None, unit_id=item.unit_id, quantity=line.quantity, movement_type="stock_issue", idempotency_key=f"sales-fulfill:{order.id}:{body.idempotency_key}:{item.id}", user_id=tenant.auth.user.id, stock_sign=-1, reserved_sign=-1, reference_type="sales_order_item", reference_id=item.id)
        item.fulfilled_quantity += line.quantity
        reservation.released_quantity += line.quantity
        if reservation.released_quantity >= reservation.quantity: reservation.status = "released"
        fulfilled_items.append(item)
    order_items = list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id))).all())
    order.status = "fulfilled" if all(item.fulfilled_quantity >= item.quantity for item in order_items) else "partially_fulfilled"
    await _commit(session); return {"order": order, "items": fulfilled_items}


@router.post("/api/v1/sales-orders/{order_id}/cancel")
async def cancel_sales_order(order_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_orders.cancel")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    order = await session.scalar(select(SalesOrder).where(SalesOrder.id == order_id, SalesOrder.organization_id == tenant.organization_id).with_for_update())
    if order is None: raise HTTPException(404, "Sales order not found")
    _branch_check(tenant, order.branch_id)
    if order.status not in {"draft", "confirmed", "partially_fulfilled"}: raise HTTPException(409, "Order cannot be cancelled in its current state")
    items = list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id))).all())
    for item in items:
        reservation = await session.scalar(select(StockReservation).where(StockReservation.organization_id == tenant.organization_id, StockReservation.reference_type == "sales_order_item", StockReservation.reference_id == item.id, StockReservation.status == "active").with_for_update())
        if reservation is None: continue
        remainder = reservation.quantity - reservation.released_quantity
        if remainder > 0:
            await post_movement(session, organization_id=tenant.organization_id, warehouse_id=reservation.warehouse_id, product_id=item.product_id, variant_id=item.variant_id, location_id=reservation.location_id, unit_id=item.unit_id, quantity=remainder, movement_type="reservation_release", idempotency_key=f"sales-order:{order.id}:release:{item.id}", user_id=tenant.auth.user.id, reserved_sign=-1, reference_type="sales_order_item", reference_id=item.id)
        reservation.released_quantity = reservation.quantity; reservation.status = "released"
    order.status = "cancelled"; order.cancelled_at = datetime.now(UTC); await _commit(session); return order


async def _invoice_paid(session: AsyncSession, invoice: Invoice) -> tuple[Decimal, Decimal, Decimal]:
    allocated = await session.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(PaymentAllocation.organization_id == invoice.organization_id, PaymentAllocation.invoice_id == invoice.id, PaymentAllocation.status == "active")) or Decimal("0")
    direct_refunds = await session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.organization_id == invoice.organization_id, Refund.invoice_id == invoice.id, Refund.credit_note_id.is_(None))) or Decimal("0")
    credits = await session.scalar(select(func.coalesce(func.sum(CreditNote.amount), 0)).where(CreditNote.organization_id == invoice.organization_id, CreditNote.invoice_id == invoice.id, CreditNote.status == "issued")) or Decimal("0")
    paid = max(Decimal("0"), allocated-direct_refunds)
    outstanding = max(Decimal("0"), invoice.grand_total-paid-credits)
    return paid, credits, outstanding


async def _refresh_invoice_status(session: AsyncSession, invoice: Invoice) -> tuple[Decimal, Decimal, Decimal]:
    paid, credits, outstanding = await _invoice_paid(session, invoice)
    if invoice.status not in {"cancelled", "draft"}:
        if outstanding == 0 and credits >= invoice.grand_total: invoice.status = "credited"
        elif outstanding == 0: invoice.status = "paid"
        elif paid > 0 or credits > 0: invoice.status = "partially_paid"
        elif invoice.due_date and invoice.due_date < date.today(): invoice.status = "overdue"
        else: invoice.status = "issued"
    return paid, credits, outstanding


async def _invoice_detail(session: AsyncSession, invoice_id: uuid.UUID, organization_id: uuid.UUID):
    invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id, Invoice.organization_id == organization_id))
    if invoice is None: raise HTTPException(404, "Invoice not found")
    items = list((await session.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice_id, InvoiceItem.organization_id == organization_id))).all())
    paid, credits, outstanding = await _invoice_paid(session, invoice)
    return {"invoice": invoice, "items": items, "paid_amount": paid, "credited_amount": credits, "outstanding_amount": outstanding}


@router.get("/api/v1/invoices")
async def list_invoices(organization_id: uuid.UUID = Query(), status_filter: str | None = Query(None, alias="status"), branch_id: uuid.UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id); query = select(Invoice).where(Invoice.organization_id == tenant.organization_id)
    scope = tenant.branch_id or branch_id
    if scope: query = query.where(Invoice.branch_id == scope)
    if status_filter: query = query.where(Invoice.status == status_filter)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list((await session.scalars(query.order_by(Invoice.created_at.desc()).offset(offset).limit(limit))).all())
    items = []
    for invoice in rows:
        paid, credits, outstanding = await _invoice_paid(session, invoice)
        items.append({"invoice": invoice, "paid_amount": paid, "credited_amount": credits, "outstanding_amount": outstanding})
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/invoices", status_code=201)
async def create_invoice(payload: InvoiceCreate, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.create")), session: AsyncSession = Depends(get_session)):
    if payload.sales_order_id:
        order = await session.scalar(select(SalesOrder).where(SalesOrder.id == payload.sales_order_id, SalesOrder.organization_id == tenant.organization_id))
        if order is None: raise HTTPException(404, "Sales order not found")
        _branch_check(tenant, order.branch_id)
        if order.status not in {"confirmed", "partially_fulfilled", "fulfilled"}: raise HTTPException(409, "Only confirmed sales orders can be invoiced")
        existing = await session.scalar(select(Invoice).where(Invoice.organization_id == tenant.organization_id, Invoice.sales_order_id == order.id))
        if existing: return await _invoice_detail(session, existing.id, tenant.organization_id)
        org = await session.get(Organization, tenant.organization_id)
        customer = await _customer(session, tenant.organization_id, order.customer_id)
        source_items = list((await session.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == order.id, SalesOrderItem.organization_id == tenant.organization_id))).all())
        number = await _number(session, tenant.organization_id, order.branch_id, "invoice")
        invoice = Invoice(organization_id=tenant.organization_id, branch_id=order.branch_id, customer_id=order.customer_id, sales_order_id=order.id, number=number, idempotency_key=f"invoice-order:{order.id}", status="draft", issue_date=date.today(), due_date=date.today(), currency=order.currency, subtotal=order.subtotal, discount_total=order.discount_total, tax_total=order.tax_total, grand_total=order.grand_total, customer_name_snapshot=customer.company_name or customer.full_name or customer.code, customer_email_snapshot=customer.email, customer_address_snapshot=order.delivery_address, organization_name_snapshot=org.name, organization_address_snapshot=org.address, organization_email_snapshot=org.email, notes=order.notes, terms=order.terms, created_by=tenant.auth.user.id)
        session.add(invoice); await session.flush()
        for item in source_items:
            session.add(InvoiceItem(organization_id=tenant.organization_id, invoice_id=invoice.id, sales_order_item_id=item.id, product_id=item.product_id, variant_id=item.variant_id, sku_snapshot=item.sku_snapshot, product_name_snapshot=item.product_name_snapshot, unit_id=item.unit_id, unit_code_snapshot=item.unit_code_snapshot, quantity=item.quantity, unit_price=item.unit_price, discount_amount=item.discount_amount, tax_rate=item.tax_rate, tax_inclusive=item.tax_inclusive, tax_amount=item.tax_amount, line_subtotal=item.line_subtotal, line_total=item.line_total))
    else:
        document = payload.document
        _branch_check(tenant, document.branch_id)
        await _validate_branch(session, tenant.organization_id, document.branch_id)
        customer = await _customer(session, tenant.organization_id, document.customer_id)
        org = await session.get(Organization, tenant.organization_id)
        totals, lines = await _price_document(session, tenant.organization_id, document)
        number = await _number(session, tenant.organization_id, document.branch_id, "invoice")
        invoice = Invoice(organization_id=tenant.organization_id, branch_id=document.branch_id, customer_id=customer.id, number=number, idempotency_key=document.idempotency_key, status="draft", issue_date=document.document_date or date.today(), due_date=document.due_date, currency=customer.currency, **totals, customer_name_snapshot=customer.company_name or customer.full_name or customer.code, customer_email_snapshot=customer.email, customer_address_snapshot=document.delivery_address, organization_name_snapshot=org.name, organization_address_snapshot=org.address, organization_email_snapshot=org.email, notes=document.notes, terms=document.terms, payment_instructions=document.payment_instructions, created_by=tenant.auth.user.id)
        session.add(invoice); await session.flush()
        for item in lines:
            item.pop("warehouse_id", None); item.pop("discount_type", None); item.pop("discount_value", None)
            session.add(InvoiceItem(organization_id=tenant.organization_id, invoice_id=invoice.id, sales_order_item_id=None, **item))
    await session.flush(); await _commit(session)
    return await _invoice_detail(session, invoice.id, tenant.organization_id)


@router.get("/api/v1/invoices/{invoice_id}")
async def get_invoice(invoice_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.read")), session: AsyncSession = Depends(get_session)):
    detail = await _invoice_detail(session, invoice_id, tenant.organization_id); _branch_check(tenant, detail["invoice"].branch_id); return detail


@router.post("/api/v1/invoices/{invoice_id}/issue")
async def issue_invoice(invoice_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.issue")), session: AsyncSession = Depends(get_session)):
    invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    if invoice is None: raise HTTPException(404, "Invoice not found")
    _branch_check(tenant, invoice.branch_id)
    if invoice.status != "draft": raise HTTPException(409, "Only draft invoices may be issued")
    invoice.status = "issued"; invoice.issued_at = datetime.now(UTC)
    if invoice.due_date is None: invoice.due_date = invoice.issue_date
    await auto_post_sales_invoice(session, invoice, tenant.auth.user.id)
    await _commit(session); return await _invoice_detail(session, invoice.id, tenant.organization_id)


@router.post("/api/v1/invoices/{invoice_id}/cancel")
async def cancel_invoice(invoice_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.cancel")), session: AsyncSession = Depends(get_session)):
    invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    if invoice is None: raise HTTPException(404, "Invoice not found")
    _branch_check(tenant, invoice.branch_id)
    paid, credits, _ = await _invoice_paid(session, invoice)
    if invoice.status not in {"draft", "issued", "overdue"} or paid or credits: raise HTTPException(409, "Invoice with payments or credits cannot be cancelled; issue a credit note instead")
    invoice.status = "cancelled"; invoice.cancelled_at = datetime.now(UTC); await _commit(session); return invoice


def _pdf_text(value: Any) -> str:
    text_value = str(value).encode("ascii", "replace").decode("ascii")
    return text_value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _make_pdf(lines: list[str]) -> bytes:
    content = ["BT", "/F1 10 Tf", "48 790 Td"]
    for index, line in enumerate(lines[:48]):
        if index: content.append("0 -15 Td")
        content.append(f"({_pdf_text(line)[:110]}) Tj")
    content.append("ET")
    stream = "\n".join(content).encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    output = bytearray(b"%PDF-1.4\n"); offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(output)); output.extend(f"{i} 0 obj\n".encode()); output.extend(obj); output.extend(b"\nendobj\n")
    xref = len(output); output.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return bytes(output)


@router.get("/api/v1/quotations/{quotation_id}/pdf")
async def quotation_pdf(quotation_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("quotations.read")), session: AsyncSession = Depends(get_session)):
    quote, items = await _quote_with_items(session, tenant.organization_id, quotation_id)
    _branch_check(tenant, quote.branch_id)
    lines = ["BIZFLOW ERP", f"QUOTATION {quote.number}", f"Customer: {quote.customer_name_snapshot}", f"Issue date: {quote.issue_date}  Expires: {quote.expiration_date or 'Not specified'}", "", "SKU | Description | Qty | Unit price | Tax | Total"]
    for item in items:
        lines.append(f"{item.sku_snapshot} | {item.product_name_snapshot} | {item.quantity} | {quote.currency} {item.unit_price} | {item.tax_rate}% | {quote.currency} {item.line_total}")
    lines.extend(["", f"Subtotal: {quote.currency} {quote.subtotal}", f"Discount: {quote.currency} {quote.discount_total}", f"Tax: {quote.currency} {quote.tax_total}", f"Grand total: {quote.currency} {quote.grand_total}", quote.terms or ""])
    return Response(_make_pdf(lines), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename={quote.number}.pdf"})


@router.get("/api/v1/invoices/{invoice_id}/pdf")
async def invoice_pdf(invoice_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.read")), session: AsyncSession = Depends(get_session)):
    detail = await _invoice_detail(session, invoice_id, tenant.organization_id); invoice: Invoice = detail["invoice"]; _branch_check(tenant, invoice.branch_id)
    lines = [invoice.organization_name_snapshot, invoice.organization_address_snapshot or "", f"INVOICE {invoice.number}", f"Customer: {invoice.customer_name_snapshot}", f"Invoice date: {invoice.issue_date}  Due: {invoice.due_date}", "", "SKU | Description | Qty | Unit price | Tax | Total"]
    for item in detail["items"]: lines.append(f"{item.sku_snapshot} | {item.product_name_snapshot} | {item.quantity} | {invoice.currency} {item.unit_price} | {item.tax_rate}% | {invoice.currency} {item.line_total}")
    lines.extend(["", f"Subtotal: {invoice.currency} {invoice.subtotal}", f"Discount: {invoice.currency} {invoice.discount_total}", f"Tax: {invoice.currency} {invoice.tax_total}", f"Grand total: {invoice.currency} {invoice.grand_total}", f"Paid: {invoice.currency} {detail['paid_amount']}", f"Outstanding: {invoice.currency} {detail['outstanding_amount']}", invoice.payment_instructions or "", invoice.terms or "", "Authorized signature: ____________________"])
    return Response(_make_pdf(lines), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename={invoice.number}.pdf"})


@router.post("/api/v1/invoices/{invoice_id}/email")
async def email_invoice(invoice_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.issue")), session: AsyncSession = Depends(get_session)):
    detail = await _invoice_detail(session, invoice_id, tenant.organization_id); invoice: Invoice = detail["invoice"]; _branch_check(tenant, invoice.branch_id)
    if invoice.status == "draft": raise HTTPException(409, "Issue the invoice before emailing it")
    if not invoice.customer_email_snapshot: raise HTTPException(422, "The customer has no email address")
    try: await send_sales_document_email(invoice.customer_email_snapshot, f"Invoice {invoice.number}", f"Invoice {invoice.number} total {invoice.currency} {invoice.grand_total}; outstanding {invoice.currency} {detail['outstanding_amount']}. The invoice is attached as a PDF in the BizFlow workspace.")
    except RuntimeError as exc: raise HTTPException(502, str(exc)) from None
    return {"status": "sent", "invoice_number": invoice.number}


@router.get("/api/v1/payments")
async def list_payments(organization_id: uuid.UUID = Query(), customer_id: uuid.UUID | None = None, branch_id: uuid.UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id); query = select(Payment).where(Payment.organization_id == tenant.organization_id)
    scope = tenant.branch_id or branch_id
    if scope: query = query.where(Payment.branch_id == scope)
    if customer_id: query = query.where(Payment.customer_id == customer_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return {"items": list((await session.scalars(query.order_by(Payment.payment_date.desc(), Payment.created_at.desc()).offset(offset).limit(limit))).all()), "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/payments", status_code=201)
async def create_payment(payload: PaymentCreate, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.create")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, payload.branch_id)
    prior = await session.scalar(select(Payment).where(Payment.organization_id == tenant.organization_id, Payment.idempotency_key == payload.idempotency_key))
    if prior: return prior
    customer = await _customer(session, tenant.organization_id, payload.customer_id); await _validate_branch(session, tenant.organization_id, payload.branch_id)
    number = await _number(session, tenant.organization_id, payload.branch_id, "payment")
    payment = Payment(organization_id=tenant.organization_id, branch_id=payload.branch_id, customer_id=customer.id, number=number, idempotency_key=payload.idempotency_key, amount=_round(payload.amount), allocated_amount=0, currency=customer.currency, method=payload.method, reference=payload.reference, status="received", payment_date=payload.payment_date or date.today(), notes=payload.notes, created_by=tenant.auth.user.id)
    session.add(payment); await session.flush(); await auto_post_customer_payment(session, payment, tenant.auth.user.id); await _commit(session); return payment


@router.get("/api/v1/payments/{payment_id}")
async def get_payment(payment_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.read")), session: AsyncSession = Depends(get_session)):
    payment = await session.scalar(select(Payment).where(Payment.id == payment_id, Payment.organization_id == tenant.organization_id))
    if payment is None: raise HTTPException(404, "Payment not found")
    _branch_check(tenant, payment.branch_id)
    allocations = list((await session.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_id == payment.id, PaymentAllocation.organization_id == tenant.organization_id).order_by(PaymentAllocation.allocated_at))).all())
    refunds = list((await session.scalars(select(Refund).where(Refund.payment_id == payment.id, Refund.organization_id == tenant.organization_id).order_by(Refund.created_at))).all())
    return {"payment": payment, "allocations": allocations, "refunds": refunds, "unallocated_amount": payment.amount-payment.allocated_amount}


@router.post("/api/v1/payments/{payment_id}/allocate")
async def allocate_payment(payment_id: uuid.UUID, payload: AllocationInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.allocate")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    payment = await session.scalar(select(Payment).where(Payment.id == payment_id, Payment.organization_id == tenant.organization_id).with_for_update())
    if payment is None: raise HTTPException(404, "Payment not found")
    _branch_check(tenant, payment.branch_id)
    existing = list((await session.scalars(select(PaymentAllocation).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.idempotency_key.like(f"{payload.idempotency_key}:%")))).all())
    if existing:
        return {"payment": payment, "allocations": existing}
    if payment.status != "received": raise HTTPException(409, "Only active payments may be allocated")
    total_request = sum((line.amount for line in payload.allocations), Decimal("0"))
    if total_request > payment.amount-payment.allocated_amount: raise HTTPException(409, "Payment allocation exceeds its unallocated amount")
    results = []
    for index, line in enumerate(sorted(payload.allocations, key=lambda x: str(x.invoice_id))):
        invoice = await session.scalar(select(Invoice).where(Invoice.id == line.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
        if invoice is None: raise HTTPException(404, "Invoice not found")
        _branch_check(tenant, invoice.branch_id)
        if invoice.customer_id != payment.customer_id or invoice.currency != payment.currency: raise HTTPException(422, "Payment and invoice customer/currency must match")
        if invoice.status not in {"issued", "partially_paid", "overdue"}: raise HTTPException(409, "Only issued invoices can receive allocations")
        _, _, outstanding = await _invoice_paid(session, invoice)
        if line.amount > outstanding: raise HTTPException(409, "Allocation exceeds invoice outstanding balance")
        allocation = PaymentAllocation(organization_id=tenant.organization_id, payment_id=payment.id, invoice_id=invoice.id, idempotency_key=f"{payload.idempotency_key}:{index}", amount=_round(line.amount), status="active")
        session.add(allocation); results.append((allocation, invoice))
    payment.allocated_amount += _round(total_request)
    await session.flush()
    for _, invoice in results: await _refresh_invoice_status(session, invoice)
    await _commit(session)
    return {"payment": payment, "allocations": [row for row, _ in results]}


@router.post("/api/v1/payments/{payment_id}/reverse")
async def reverse_payment(payment_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.reverse")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    payment = await session.scalar(select(Payment).where(Payment.id == payment_id, Payment.organization_id == tenant.organization_id).with_for_update())
    if payment is None: raise HTTPException(404, "Payment not found")
    _branch_check(tenant, payment.branch_id)
    if payment.status != "received": raise HTTPException(409, "Only unrefunded received payments can be reversed")
    if await session.scalar(select(Refund.id).where(Refund.organization_id == tenant.organization_id, Refund.payment_id == payment.id).limit(1)) is not None: raise HTTPException(409, "A refunded payment cannot be reversed")
    allocations = list((await session.scalars(select(PaymentAllocation).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.payment_id == payment.id, PaymentAllocation.status == "active").with_for_update())).all())
    invoices = []
    for allocation in allocations:
        allocation.status = "reversed"
        invoice = await session.scalar(select(Invoice).where(Invoice.id == allocation.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
        if invoice: invoices.append(invoice)
    payment.status = "reversed"; payment.allocated_amount = Decimal("0"); payment.reversed_at = datetime.now(UTC)
    for invoice in invoices: await _refresh_invoice_status(session, invoice)
    await _commit(session); return payment


@router.post("/api/v1/payments/{payment_id}/refund")
async def refund_payment(payment_id: uuid.UUID, payload: PaymentRefundInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.reverse")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    prior = await session.scalar(select(Refund).where(Refund.organization_id == tenant.organization_id, Refund.idempotency_key == payload.idempotency_key))
    if prior: return prior
    payment = await session.scalar(select(Payment).where(Payment.id == payment_id, Payment.organization_id == tenant.organization_id).with_for_update())
    if payment is None: raise HTTPException(404, "Payment not found")
    _branch_check(tenant, payment.branch_id)
    if payment.status not in {"received", "partially_refunded"}: raise HTTPException(409, "Payment is not refundable")
    if payload.invoice_id is None: raise HTTPException(422, "Select the invoice to which this payment was allocated")
    invoice = await session.scalar(select(Invoice).where(Invoice.id == payload.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    if invoice is None: raise HTTPException(404, "Invoice not found")
    allocated = await session.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.payment_id == payment.id, PaymentAllocation.invoice_id == invoice.id, PaymentAllocation.status == "active")) or Decimal("0")
    already_refunded = await session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.organization_id == tenant.organization_id, Refund.payment_id == payment.id, Refund.invoice_id == invoice.id, Refund.credit_note_id.is_(None))) or Decimal("0")
    if payload.amount > allocated-already_refunded: raise HTTPException(409, "Refund exceeds the payment's refundable allocation")
    refund = Refund(organization_id=tenant.organization_id, payment_id=payment.id, invoice_id=invoice.id, idempotency_key=payload.idempotency_key, amount=_round(payload.amount), method=payload.method, reference=payload.reference, reason=payload.reason, created_by=tenant.auth.user.id)
    session.add(refund); await session.flush()
    total_refunds = await session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.organization_id == tenant.organization_id, Refund.payment_id == payment.id)) or Decimal("0")
    payment.status = "refunded" if total_refunds >= payment.amount else "partially_refunded"
    await _refresh_invoice_status(session, invoice); await _commit(session); return refund


@router.get("/api/v1/credit-notes")
async def list_credit_notes(organization_id: uuid.UUID = Query(), invoice_id: uuid.UUID | None = None, tenant: TenantAuthorizationContext = Depends(sales_permission("invoices.read")), session: AsyncSession = Depends(get_session)):
    query = select(CreditNote).where(CreditNote.organization_id == tenant.organization_id)
    if invoice_id: query = query.where(CreditNote.invoice_id == invoice_id)
    return list((await session.scalars(query.order_by(CreditNote.created_at.desc()))).all())


@router.post("/api/v1/credit-notes", status_code=201)
async def create_credit_note(payload: CreditNoteCreate, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("credit_notes.create")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    invoice = await session.scalar(select(Invoice).where(Invoice.id == payload.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    if invoice is None: raise HTTPException(404, "Invoice not found")
    _branch_check(tenant, invoice.branch_id)
    if invoice.status in {"draft", "cancelled"}: raise HTTPException(409, "Credit notes require an issued invoice")
    _, _, outstanding = await _invoice_paid(session, invoice)
    credited = await session.scalar(select(func.coalesce(func.sum(CreditNote.amount), 0)).where(CreditNote.organization_id == tenant.organization_id, CreditNote.invoice_id == invoice.id, CreditNote.status == "issued")) or Decimal("0")
    if payload.amount > invoice.grand_total - credited: raise HTTPException(409, "Credit note exceeds the remaining invoice value")
    note = CreditNote(organization_id=tenant.organization_id, branch_id=invoice.branch_id, customer_id=invoice.customer_id, invoice_id=invoice.id, number=await _number(session, tenant.organization_id, invoice.branch_id, "credit_note"), amount=_round(payload.amount), currency=invoice.currency, reason=payload.reason, status="issued", created_by=tenant.auth.user.id)
    session.add(note); await session.flush(); session.add(CreditNoteItem(organization_id=tenant.organization_id, credit_note_id=note.id, description_snapshot=payload.description, quantity=1, amount=note.amount))
    await session.flush(); await _refresh_invoice_status(session, invoice); await _commit(session); return note


@router.get("/api/v1/refunds")
async def list_refunds(organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("payments.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(Refund).where(Refund.organization_id == tenant.organization_id).order_by(Refund.created_at.desc()))).all())


@router.get("/api/v1/sales-returns")
async def list_sales_returns(organization_id: uuid.UUID = Query(), status_filter: str | None = Query(None, alias="status"), branch_id: uuid.UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_returns.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id); query = select(SalesReturn).where(SalesReturn.organization_id == tenant.organization_id)
    scope = tenant.branch_id or branch_id
    if scope: query = query.where(SalesReturn.branch_id == scope)
    if status_filter: query = query.where(SalesReturn.status == status_filter)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return {"items": list((await session.scalars(query.order_by(SalesReturn.created_at.desc()).offset(offset).limit(limit))).all()), "total": total, "offset": offset, "limit": limit}


@router.get("/api/v1/sales-returns/{return_id}")
async def get_sales_return(return_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_returns.read")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(SalesReturn).where(SalesReturn.id == return_id, SalesReturn.organization_id == tenant.organization_id))
    if record is None:
        raise HTTPException(404, "Sales return not found")
    _branch_check(tenant, record.branch_id)
    items = list((await session.scalars(select(SalesReturnItem).where(
        SalesReturnItem.sales_return_id == record.id,
        SalesReturnItem.organization_id == tenant.organization_id,
    ))).all())
    return {"return": record, "items": items}


@router.post("/api/v1/sales-returns", status_code=201)
async def create_sales_return(payload: SalesReturnCreate, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_returns.create")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id); _branch_check(tenant, payload.branch_id)
    prior = await session.scalar(select(SalesReturn).where(SalesReturn.organization_id == tenant.organization_id, SalesReturn.idempotency_key == payload.idempotency_key))
    if prior: return {"return": prior, "items": list((await session.scalars(select(SalesReturnItem).where(SalesReturnItem.sales_return_id == prior.id))).all())}
    invoice = await session.scalar(select(Invoice).where(Invoice.id == payload.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    if invoice is None: raise HTTPException(404, "Invoice not found")
    _branch_check(tenant, invoice.branch_id)
    if invoice.status in {"draft", "cancelled"}: raise HTTPException(409, "Returns require an issued invoice")
    await _validate_branch(session, tenant.organization_id, payload.branch_id)
    result_items = []; amount = Decimal("0")
    for line in payload.lines:
        invoice_item = await session.scalar(select(InvoiceItem).where(InvoiceItem.id == line.invoice_item_id, InvoiceItem.invoice_id == invoice.id, InvoiceItem.organization_id == tenant.organization_id))
        if invoice_item is None: raise HTTPException(422, "Return line must reference an item on this invoice")
        previously_returned = await session.scalar(select(func.coalesce(func.sum(SalesReturnItem.quantity), 0)).join(SalesReturn, SalesReturn.id == SalesReturnItem.sales_return_id).where(SalesReturn.organization_id == tenant.organization_id, SalesReturn.invoice_id == invoice.id, SalesReturnItem.invoice_item_id == invoice_item.id, SalesReturn.status != "rejected")) or Decimal("0")
        if previously_returned + line.quantity > invoice_item.quantity: raise HTTPException(409, "Return quantity exceeds invoiced quantity remaining")
        line_amount = _round(invoice_item.line_total * line.quantity / invoice_item.quantity)
        amount += line_amount
        result_items.append((line, invoice_item, line_amount))
    return_record = SalesReturn(organization_id=tenant.organization_id, branch_id=payload.branch_id or invoice.branch_id, customer_id=invoice.customer_id, invoice_id=invoice.id, number=await _number(session, tenant.organization_id, payload.branch_id or invoice.branch_id, "sales_return"), idempotency_key=payload.idempotency_key, status="pending_approval", reason=payload.reason, refundable_amount=_round(amount), created_by=tenant.auth.user.id)
    session.add(return_record); await session.flush()
    for line, invoice_item, line_amount in result_items:
        if line.restock_quantity > 0 and invoice_item.sales_order_item_id is None: raise HTTPException(409, "A directly-created invoice has no fulfillment cost history for safe restocking")
        if line.restock_warehouse_id:
            warehouse = await session.scalar(select(Warehouse).where(Warehouse.id == line.restock_warehouse_id, Warehouse.organization_id == tenant.organization_id, Warehouse.is_active.is_(True)))
            if warehouse is None: raise HTTPException(422, "Restock warehouse is not active in this organization")
        session.add(SalesReturnItem(organization_id=tenant.organization_id, sales_return_id=return_record.id, invoice_item_id=invoice_item.id, quantity=line.quantity, unit_amount=_round(line_amount/line.quantity), restock_quantity=line.restock_quantity, restock_warehouse_id=line.restock_warehouse_id, condition=line.condition))
    await session.flush(); await _commit(session)
    return {"return": return_record, "items": list((await session.scalars(select(SalesReturnItem).where(SalesReturnItem.sales_return_id == return_record.id))).all())}


@router.post("/api/v1/sales-returns/{return_id}/approve")
async def approve_sales_return(return_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_returns.approve")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    record = await session.scalar(select(SalesReturn).where(SalesReturn.id == return_id, SalesReturn.organization_id == tenant.organization_id).with_for_update())
    if record is None: raise HTTPException(404, "Sales return not found")
    _branch_check(tenant, record.branch_id)
    if record.status != "pending_approval": raise HTTPException(409, "Only pending returns may be approved")
    invoice = await session.scalar(select(Invoice).where(Invoice.id == record.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    credits = await session.scalar(select(func.coalesce(func.sum(CreditNote.amount), 0)).where(CreditNote.organization_id == tenant.organization_id, CreditNote.invoice_id == invoice.id, CreditNote.status == "issued")) or Decimal("0")
    if record.refundable_amount > invoice.grand_total-credits: raise HTTPException(409, "Return credit exceeds the remaining invoice value")
    note = CreditNote(organization_id=tenant.organization_id, branch_id=record.branch_id, customer_id=record.customer_id, invoice_id=invoice.id, number=await _number(session, tenant.organization_id, record.branch_id, "credit_note"), amount=record.refundable_amount, currency=invoice.currency, reason=f"Sales return {record.number}: {record.reason}", status="issued", created_by=tenant.auth.user.id)
    session.add(note); await session.flush(); record.credit_note_id = note.id
    items = list((await session.scalars(select(SalesReturnItem).where(SalesReturnItem.sales_return_id == record.id, SalesReturnItem.organization_id == tenant.organization_id))).all())
    for item in items:
        invoice_item = await session.get(InvoiceItem, item.invoice_item_id)
        session.add(CreditNoteItem(organization_id=tenant.organization_id, credit_note_id=note.id, product_id=invoice_item.product_id, description_snapshot=invoice_item.product_name_snapshot, quantity=item.quantity, amount=item.unit_amount*item.quantity))
    record.status = "approved"; record.approved_by = tenant.auth.user.id
    await session.flush(); await _refresh_invoice_status(session, invoice); await _commit(session); return {"return": record, "credit_note": note}


@router.post("/api/v1/sales-returns/{return_id}/receive")
async def receive_sales_return(return_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_returns.receive")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    record = await session.scalar(select(SalesReturn).where(SalesReturn.id == return_id, SalesReturn.organization_id == tenant.organization_id).with_for_update())
    if record is None: raise HTTPException(404, "Sales return not found")
    _branch_check(tenant, record.branch_id)
    if record.status != "approved": raise HTTPException(409, "Approve the return before receiving it")
    lines = list((await session.scalars(select(SalesReturnItem).where(SalesReturnItem.sales_return_id == record.id, SalesReturnItem.organization_id == tenant.organization_id))).all())
    for item in lines:
        if item.restock_quantity <= 0: continue
        invoice_item = await session.get(InvoiceItem, item.invoice_item_id)
        if invoice_item.sales_order_item_id is None: raise HTTPException(409, "No sales fulfillment movement exists for restock valuation")
        cost = await session.scalar(select(StockMovement.unit_cost).where(StockMovement.organization_id == tenant.organization_id, StockMovement.reference_type == "sales_order_item", StockMovement.reference_id == invoice_item.sales_order_item_id, StockMovement.movement_type == "stock_issue").order_by(StockMovement.created_at.desc()).limit(1))
        if cost is None: raise HTTPException(409, "Original inventory cost is unavailable for safe restocking")
        await post_movement(session, organization_id=tenant.organization_id, warehouse_id=item.restock_warehouse_id, product_id=invoice_item.product_id, variant_id=invoice_item.variant_id, location_id=None, unit_id=invoice_item.unit_id, quantity=item.restock_quantity, movement_type="stock_receipt", idempotency_key=f"sales-return:{record.id}:restock:{item.id}", user_id=tenant.auth.user.id, unit_cost=cost, reference_type="sales_return_item", reference_id=item.id, cost_is_product_unit=True, notes=f"Restock from return {record.number}")
    record.status = "received"; await _commit(session); return {"return": record, "items": lines}


@router.post("/api/v1/sales-returns/{return_id}/refund")
async def refund_sales_return(return_id: uuid.UUID, payload: ReturnRefundInput, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(sales_permission("sales_returns.refund")), session: AsyncSession = Depends(get_session)):
    await _lock_organization(session, tenant.organization_id)
    existing = list((await session.scalars(select(Refund).where(Refund.organization_id == tenant.organization_id, Refund.idempotency_key.like(f"{payload.idempotency_key}:%")))).all())
    if existing: return {"return": await session.get(SalesReturn, return_id), "refunds": existing}
    record = await session.scalar(select(SalesReturn).where(SalesReturn.id == return_id, SalesReturn.organization_id == tenant.organization_id).with_for_update())
    if record is None: raise HTTPException(404, "Sales return not found")
    _branch_check(tenant, record.branch_id)
    if record.status != "received" or record.credit_note_id is None: raise HTTPException(409, "Return must be approved and received before refunding")
    invoice = await session.scalar(select(Invoice).where(Invoice.id == record.invoice_id, Invoice.organization_id == tenant.organization_id).with_for_update())
    paid, credits, _ = await _invoice_paid(session, invoice)
    previously_refunded = await session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.organization_id == tenant.organization_id, Refund.invoice_id == invoice.id)) or Decimal("0")
    refund_due = max(Decimal("0"), paid-(invoice.grand_total-credits)-previously_refunded)
    if refund_due == 0:
        record.status = "completed"; await _commit(session); return {"return": record, "refunds": [], "message": "The credit was applied to the customer account; no paid amount is refundable."}
    allocations = list((await session.execute(select(PaymentAllocation, Payment).join(Payment, Payment.id == PaymentAllocation.payment_id).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.invoice_id == invoice.id, PaymentAllocation.status == "active", Payment.status.in_(("received", "partially_refunded"))).order_by(Payment.payment_date, Payment.id).with_for_update())).all())
    created = []; remaining = refund_due
    for index, (allocation, payment) in enumerate(allocations):
        already = await session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.organization_id == tenant.organization_id, Refund.payment_id == payment.id, Refund.invoice_id == invoice.id)) or Decimal("0")
        available = max(Decimal("0"), allocation.amount-already)
        amount = min(remaining, available)
        if amount <= 0: continue
        refund = Refund(organization_id=tenant.organization_id, payment_id=payment.id, credit_note_id=record.credit_note_id, invoice_id=invoice.id, idempotency_key=f"{payload.idempotency_key}:{index}", amount=amount, method=payload.method, reference=payload.reference, reason=f"Sales return {record.number}", created_by=tenant.auth.user.id)
        session.add(refund); created.append(refund); remaining -= amount
        if remaining == 0: break
    if remaining > 0: raise HTTPException(409, "Refund amount is greater than the remaining payment allocations")
    record.status = "completed"; await session.flush(); await _commit(session)
    return {"return": record, "refunds": created}


@router.get("/api/v1/customers/{customer_id}/statement")
async def customer_statement(customer_id: uuid.UUID, organization_id: uuid.UUID = Query(), format: str = Query("json", pattern="^(json|csv|pdf)$"), branch_id: uuid.UUID | None = None, tenant: TenantAuthorizationContext = Depends(sales_permission("sales.reports.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id); customer = await _customer(session, tenant.organization_id, customer_id)
    scope = tenant.branch_id or branch_id
    inv_q = select(Invoice).where(Invoice.organization_id == tenant.organization_id, Invoice.customer_id == customer.id, Invoice.status != "cancelled")
    if scope: inv_q = inv_q.where(Invoice.branch_id == scope)
    invoices = list((await session.scalars(inv_q)).all()); invoice_map = {i.id: i for i in invoices}; entries = []
    for invoice in invoices:
        entries.append({"date": invoice.issue_date, "type": "invoice", "number": invoice.number, "description": f"Invoice {invoice.number}", "debit": invoice.grand_total, "credit": Decimal("0")})
        allocations = list((await session.scalars(select(PaymentAllocation).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.invoice_id == invoice.id, PaymentAllocation.status == "active"))).all())
        for allocation in allocations:
            payment = await session.get(Payment, allocation.payment_id)
            if payment and payment.status != "reversed": entries.append({"date": payment.payment_date, "type": "payment", "number": payment.number, "description": f"Payment {payment.number}", "debit": Decimal("0"), "credit": allocation.amount})
        credits = list((await session.scalars(select(CreditNote).where(CreditNote.organization_id == tenant.organization_id, CreditNote.invoice_id == invoice.id, CreditNote.status == "issued"))).all())
        for note in credits: entries.append({"date": note.created_at.date(), "type": "credit_note", "number": note.number, "description": note.reason, "debit": Decimal("0"), "credit": note.amount})
        refunds = list((await session.scalars(select(Refund).where(Refund.organization_id == tenant.organization_id, Refund.invoice_id == invoice.id))).all())
        for refund in refunds: entries.append({"date": refund.created_at.date(), "type": "refund", "number": str(refund.id), "description": refund.reason, "debit": refund.amount, "credit": Decimal("0")})
    entries.sort(key=lambda row: (row["date"], row["type"], row["number"]))
    running = Decimal("0")
    for row in entries:
        running += row["debit"]-row["credit"]; row["balance"] = running
    if format == "csv":
        output = io.StringIO(); writer = csv.writer(output); writer.writerow(["Date", "Type", "Number", "Description", "Debit", "Credit", "Balance"])
        for row in entries: writer.writerow([row["date"], row["type"], row["number"], row["description"], row["debit"], row["credit"], row["balance"]])
        return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename=statement-{customer.code}.csv"})
    if format == "pdf":
        pdf_lines = [f"Customer statement - {customer.company_name or customer.full_name or customer.code}", f"Currency: {customer.currency}", "Opening balance: 0.00 (no opening balance configured)", "Date | Type | Reference | Debit | Credit | Balance"]
        for row in entries: pdf_lines.append(f"{row['date']} | {row['type']} | {row['number']} | {row['debit']} | {row['credit']} | {row['balance']}")
        return Response(_make_pdf(pdf_lines), media_type="application/pdf", headers={"Content-Disposition": f"inline; filename=statement-{customer.code}.pdf"})
    return {"customer": {"id": customer.id, "name": customer.company_name or customer.full_name, "currency": customer.currency}, "opening_balance": Decimal("0"), "opening_balance_source": "No opening balance is configured; statement begins with recorded transactions.", "items": entries, "closing_balance": running}


@router.get("/api/v1/sales/reports/summary")
async def sales_summary(organization_id: uuid.UUID = Query(), branch_id: uuid.UUID | None = None, tenant: TenantAuthorizationContext = Depends(sales_permission("sales.reports.read")), session: AsyncSession = Depends(get_session)):
    _branch_check(tenant, branch_id); scope = tenant.branch_id or branch_id
    order_q = select(SalesOrder).where(SalesOrder.organization_id == tenant.organization_id, SalesOrder.status.in_(("confirmed", "partially_fulfilled", "fulfilled")))
    invoice_q = select(Invoice).where(Invoice.organization_id == tenant.organization_id, Invoice.status.in_(("issued", "partially_paid", "paid", "overdue", "credited")))
    payment_q = select(PaymentAllocation).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.status == "active")
    quote_q = select(func.count()).select_from(Quotation).where(Quotation.organization_id == tenant.organization_id, Quotation.status == "sent")
    if scope:
        order_q = order_q.where(SalesOrder.branch_id == scope); invoice_q = invoice_q.where(Invoice.branch_id == scope)
        payment_q = payment_q.join(Invoice, Invoice.id == PaymentAllocation.invoice_id).where(Invoice.branch_id == scope); quote_q = quote_q.where(Quotation.branch_id == scope)
    orders = list((await session.scalars(order_q)).all()); invoices = list((await session.scalars(invoice_q)).all())
    collected = sum((await session.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(PaymentAllocation.organization_id == tenant.organization_id, PaymentAllocation.invoice_id == invoice.id, PaymentAllocation.status == "active")) or Decimal("0") for invoice in invoices), Decimal("0"))
    refunds = await session.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.organization_id == tenant.organization_id, Refund.invoice_id.in_([i.id for i in invoices] or [uuid.UUID(int=0)]))) or Decimal("0")
    receivable = Decimal("0")
    for invoice in invoices:
        _, _, outstanding = await _invoice_paid(session, invoice); receivable += outstanding
    trends: dict[str, Decimal] = {}
    for order in orders:
        key = order.order_date.strftime("%Y-%m")
        trends[key] = trends.get(key, Decimal("0"))+order.grand_total
    pending = await session.scalar(quote_q) or 0
    recent = sorted(orders, key=lambda order: order.created_at, reverse=True)[:10]
    return {"total_sales": sum((o.grand_total for o in orders), Decimal("0")), "invoiced_amount": sum((i.grand_total for i in invoices), Decimal("0")), "collected_payments": max(Decimal("0"), collected-refunds), "outstanding_receivables": receivable, "pending_quotations": pending, "monthly_sales": [{"month": key, "amount": value} for key, value in sorted(trends.items())], "recent_sales": recent}
