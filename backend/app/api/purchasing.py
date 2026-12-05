"""Purchasing and procurement APIs: requisitions, POs, receiving, bills, payments, returns, reports."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import (
    Product, ProductVariant, StockMovement, Supplier, UnitOfMeasure, Warehouse,
)
from app.models.purchasing import (
    GoodsReceipt, GoodsReceiptItem, PurchaseOrder, PurchaseOrderItem, PurchaseRequisition,
    PurchaseRequisitionItem, PurchaseReturn, PurchaseReturnItem, SupplierBill, SupplierBillItem,
    SupplierPayment, SupplierPaymentAllocation,
)
from app.schemas.purchasing import (
    BillPostInput, POFromRequisitionInput, PurchaseOrderInput, PurchaseReturnInput, ReceiptInput,
    RejectInput, RequisitionInput, SupplierBillInput, SupplierPaymentInput,
)
from app.services.audit import add_audit_event
from app.services.inventory import post_movement
from app.services.accounting import auto_post_supplier_bill, auto_post_supplier_payment
from app.services.purchasing import (
    ensure_branch_scope, get_supplier, get_warehouse, money, next_number, price_po_lines,
    qty, record_payable_posting, refresh_bill_status, refresh_po_status, validate_branch,
)

router = APIRouter(tags=["purchasing and procurement"])


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Conflicting purchasing document or idempotency key") from exc


def _po_payload(po: PurchaseOrder, items: list[PurchaseOrderItem]):
    return {"purchase_order": po, "items": items}


async def _get_po(session: AsyncSession, org_id: UUID, po_id: UUID, *, for_update=False) -> PurchaseOrder:
    stmt = select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == org_id)
    if for_update:
        stmt = stmt.with_for_update()
    po = await session.scalar(stmt)
    if po is None:
        raise HTTPException(404, "Purchase order not found")
    return po


async def _get_req(session: AsyncSession, org_id: UUID, req_id: UUID, *, for_update=False) -> PurchaseRequisition:
    stmt = select(PurchaseRequisition).where(PurchaseRequisition.id == req_id, PurchaseRequisition.organization_id == org_id)
    if for_update:
        stmt = stmt.with_for_update()
    rec = await session.scalar(stmt)
    if rec is None:
        raise HTTPException(404, "Purchase requisition not found")
    return rec


# ---- Requisitions ----
@router.get("/api/v1/purchase-requisitions")
async def list_requisitions(
    organization_id: UUID = Query(), status: str | None = None, search: str | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")),
    session: AsyncSession = Depends(get_session),
):
    q = select(PurchaseRequisition).where(PurchaseRequisition.organization_id == tenant.organization_id)
    if tenant.branch_id:
        q = q.where(PurchaseRequisition.branch_id == tenant.branch_id)
    if status:
        q = q.where(PurchaseRequisition.status == status)
    if search:
        p = f"%{search.strip()}%"
        q = q.where(or_(PurchaseRequisition.number.ilike(p), PurchaseRequisition.notes.ilike(p)))
    total = await session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list((await session.scalars(q.order_by(PurchaseRequisition.created_at.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/purchase-requisitions", status_code=201)
async def create_requisition(
    payload: RequisitionInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")),
    session: AsyncSession = Depends(get_session),
):
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    prior = await session.scalar(select(PurchaseRequisition).where(PurchaseRequisition.organization_id == tenant.organization_id, PurchaseRequisition.idempotency_key == payload.idempotency_key))
    if prior:
        items = list((await session.scalars(select(PurchaseRequisitionItem).where(PurchaseRequisitionItem.requisition_id == prior.id))).all())
        return {"requisition": prior, "items": items}
    await validate_branch(session, tenant.organization_id, payload.branch_id)
    if payload.preferred_supplier_id:
        await get_supplier(session, tenant.organization_id, payload.preferred_supplier_id)
    number = await next_number(session, organization_id=tenant.organization_id, branch_id=payload.branch_id, document_type="requisition", prefix="PR")
    rec = PurchaseRequisition(
        organization_id=tenant.organization_id, branch_id=payload.branch_id, number=number,
        idempotency_key=payload.idempotency_key, status="draft", requested_by=tenant.auth.user.id,
        preferred_supplier_id=payload.preferred_supplier_id, required_date=payload.required_date,
        notes=payload.notes, attachments=[a.model_dump() for a in payload.attachments],
    )
    session.add(rec)
    await session.flush()
    for item in payload.items:
        product = await session.scalar(select(Product.id).where(Product.id == item.product_id, Product.organization_id == tenant.organization_id, Product.status == "active", Product.archived_at.is_(None)))
        if product is None:
            raise HTTPException(422, "Requisition product is unavailable")
        if item.variant_id:
            v = await session.scalar(select(ProductVariant.id).where(ProductVariant.id == item.variant_id, ProductVariant.product_id == item.product_id, ProductVariant.organization_id == tenant.organization_id, ProductVariant.status == "active", ProductVariant.archived_at.is_(None)))
            if v is None:
                raise HTTPException(422, "Product variant is invalid")
        if item.preferred_supplier_id:
            await get_supplier(session, tenant.organization_id, item.preferred_supplier_id)
        session.add(PurchaseRequisitionItem(organization_id=tenant.organization_id, requisition_id=rec.id, **item.model_dump()))
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_requisition.created", entity_type="purchase_requisition", entity_id=rec.id, metadata={"number": number})
    await _commit(session)
    items = list((await session.scalars(select(PurchaseRequisitionItem).where(PurchaseRequisitionItem.requisition_id == rec.id))).all())
    return {"requisition": rec, "items": items}


@router.get("/api/v1/purchase-requisitions/{requisition_id}")
async def get_requisition(
    requisition_id: UUID, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")),
    session: AsyncSession = Depends(get_session),
):
    rec = await _get_req(session, tenant.organization_id, requisition_id)
    ensure_branch_scope(tenant.branch_id, rec.branch_id)
    items = list((await session.scalars(select(PurchaseRequisitionItem).where(PurchaseRequisitionItem.requisition_id == rec.id))).all())
    return {"requisition": rec, "items": items}


@router.put("/api/v1/purchase-requisitions/{requisition_id}")
async def update_requisition(
    requisition_id: UUID, payload: RequisitionInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")),
    session: AsyncSession = Depends(get_session),
):
    rec = await _get_req(session, tenant.organization_id, requisition_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, rec.branch_id)
    if rec.status != "draft":
        raise HTTPException(409, "Only draft requisitions can be edited")
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    await validate_branch(session, tenant.organization_id, payload.branch_id)
    if payload.preferred_supplier_id:
        await get_supplier(session, tenant.organization_id, payload.preferred_supplier_id)
    rec.branch_id = payload.branch_id
    rec.preferred_supplier_id = payload.preferred_supplier_id
    rec.required_date = payload.required_date
    rec.notes = payload.notes
    rec.attachments = [a.model_dump() for a in payload.attachments]
    await session.execute(
        PurchaseRequisitionItem.__table__.delete().where(PurchaseRequisitionItem.requisition_id == rec.id, PurchaseRequisitionItem.organization_id == tenant.organization_id)
    )
    for item in payload.items:
        product = await session.scalar(select(Product.id).where(Product.id == item.product_id, Product.organization_id == tenant.organization_id, Product.status == "active", Product.archived_at.is_(None)))
        if product is None:
            raise HTTPException(422, "Requisition product is unavailable")
        session.add(PurchaseRequisitionItem(organization_id=tenant.organization_id, requisition_id=rec.id, **item.model_dump()))
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_requisition.updated", entity_type="purchase_requisition", entity_id=rec.id)
    await _commit(session)
    items = list((await session.scalars(select(PurchaseRequisitionItem).where(PurchaseRequisitionItem.requisition_id == rec.id))).all())
    return {"requisition": rec, "items": items}


@router.post("/api/v1/purchase-requisitions/{requisition_id}/submit")
async def submit_requisition(requisition_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    rec = await _get_req(session, tenant.organization_id, requisition_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, rec.branch_id)
    if rec.status != "draft":
        raise HTTPException(409, "Only draft requisitions can be submitted")
    rec.status = "submitted"
    rec.submitted_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_requisition.submitted", entity_type="purchase_requisition", entity_id=rec.id)
    await _commit(session)
    return rec


@router.post("/api/v1/purchase-requisitions/{requisition_id}/approve")
async def approve_requisition(requisition_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.approve")), session: AsyncSession = Depends(get_session)):
    rec = await _get_req(session, tenant.organization_id, requisition_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, rec.branch_id)
    if rec.status != "submitted":
        raise HTTPException(409, "Only submitted requisitions can be approved")
    rec.status = "approved"
    rec.approved_by = tenant.auth.user.id
    rec.approved_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_requisition.approved", entity_type="purchase_requisition", entity_id=rec.id)
    await _commit(session)
    return rec


@router.post("/api/v1/purchase-requisitions/{requisition_id}/reject")
async def reject_requisition(requisition_id: UUID, payload: RejectInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.approve")), session: AsyncSession = Depends(get_session)):
    rec = await _get_req(session, tenant.organization_id, requisition_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, rec.branch_id)
    if rec.status != "submitted":
        raise HTTPException(409, "Only submitted requisitions can be rejected")
    rec.status = "rejected"
    rec.rejected_at = datetime.now(UTC)
    rec.rejection_reason = payload.reason
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_requisition.rejected", entity_type="purchase_requisition", entity_id=rec.id, metadata={"reason": payload.reason})
    await _commit(session)
    return rec


@router.post("/api/v1/purchase-requisitions/{requisition_id}/cancel")
async def cancel_requisition(requisition_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    rec = await _get_req(session, tenant.organization_id, requisition_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, rec.branch_id)
    if rec.status in {"approved", "cancelled"}:
        raise HTTPException(409, "Requisition cannot be cancelled in its current state")
    rec.status = "cancelled"
    rec.cancelled_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_requisition.cancelled", entity_type="purchase_requisition", entity_id=rec.id)
    await _commit(session)
    return rec


# ---- Purchase Orders ----
@router.get("/api/v1/purchase-orders")
async def list_purchase_orders(
    organization_id: UUID = Query(), status: str | None = None, supplier_id: UUID | None = None,
    search: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")),
    session: AsyncSession = Depends(get_session),
):
    q = select(PurchaseOrder).where(PurchaseOrder.organization_id == tenant.organization_id)
    if tenant.branch_id:
        q = q.where(PurchaseOrder.branch_id == tenant.branch_id)
    if status:
        q = q.where(PurchaseOrder.status == status)
    if supplier_id:
        q = q.where(PurchaseOrder.supplier_id == supplier_id)
    if search:
        p = f"%{search.strip()}%"
        q = q.where(or_(PurchaseOrder.number.ilike(p), PurchaseOrder.supplier_name_snapshot.ilike(p)))
    total = await session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list((await session.scalars(q.order_by(PurchaseOrder.created_at.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


async def _create_po(session, tenant, payload: PurchaseOrderInput, request: Request):
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    prior = await session.scalar(select(PurchaseOrder).where(PurchaseOrder.organization_id == tenant.organization_id, PurchaseOrder.idempotency_key == payload.idempotency_key))
    if prior:
        items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == prior.id))).all())
        return _po_payload(prior, items)
    await validate_branch(session, tenant.organization_id, payload.branch_id)
    supplier = await get_supplier(session, tenant.organization_id, payload.supplier_id)
    warehouse = await get_warehouse(session, tenant.organization_id, payload.warehouse_id, payload.branch_id)
    if payload.requisition_id:
        req = await _get_req(session, tenant.organization_id, payload.requisition_id)
        if req.status != "approved":
            raise HTTPException(409, "Only approved requisitions can be converted to purchase orders")
    currency = (payload.currency or supplier.currency or "USD").upper()
    totals, priced = await price_po_lines(session, tenant.organization_id, payload.items, payload.additional_charges)
    number = await next_number(session, organization_id=tenant.organization_id, branch_id=payload.branch_id, document_type="purchase_order", prefix="PO")
    po = PurchaseOrder(
        organization_id=tenant.organization_id, branch_id=payload.branch_id, supplier_id=supplier.id,
        warehouse_id=warehouse.id, requisition_id=payload.requisition_id, number=number,
        idempotency_key=payload.idempotency_key, status="draft", order_date=payload.order_date or date.today(),
        expected_date=payload.expected_date, currency=currency, notes=payload.notes, terms=payload.terms,
        supplier_name_snapshot=supplier.company_name, created_by=tenant.auth.user.id, **totals,
    )
    session.add(po)
    await session.flush()
    for line in priced:
        session.add(PurchaseOrderItem(organization_id=tenant.organization_id, purchase_order_id=po.id, **line))
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_order.created", entity_type="purchase_order", entity_id=po.id, metadata={"number": number})
    await _commit(session)
    items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id))).all())
    return _po_payload(po, items)


@router.post("/api/v1/purchase-orders", status_code=201)
async def create_purchase_order(payload: PurchaseOrderInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    return await _create_po(session, tenant, payload, request)


@router.post("/api/v1/purchase-requisitions/{requisition_id}/create-po", status_code=201)
async def create_po_from_requisition(requisition_id: UUID, payload: POFromRequisitionInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    req = await _get_req(session, tenant.organization_id, requisition_id)
    ensure_branch_scope(tenant.branch_id, req.branch_id)
    if req.status != "approved":
        raise HTTPException(409, "Only approved requisitions can be converted to purchase orders")
    req_items = list((await session.scalars(select(PurchaseRequisitionItem).where(PurchaseRequisitionItem.requisition_id == req.id))).all())
    items = []
    for item in req_items:
        price = payload.unit_prices.get(item.product_id) or payload.unit_prices.get(item.id) or Decimal("0")
        items.append({
            "product_id": item.product_id, "variant_id": item.variant_id, "quantity": item.quantity,
            "unit_price": price, "discount_type": "none", "discount_value": Decimal("0"), "tax_rate": Decimal("0"), "tax_inclusive": False,
        })
    po_payload = PurchaseOrderInput(
        supplier_id=payload.supplier_id, warehouse_id=payload.warehouse_id, branch_id=payload.branch_id or req.branch_id,
        requisition_id=req.id, order_date=payload.order_date, expected_date=payload.expected_date,
        additional_charges=payload.additional_charges, notes=payload.notes, terms=payload.terms,
        idempotency_key=payload.idempotency_key, items=items,
    )
    return await _create_po(session, tenant, po_payload, request)


@router.get("/api/v1/purchase-orders/{po_id}")
async def get_purchase_order(po_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id))).all())
    receipts = list((await session.scalars(select(GoodsReceipt).where(GoodsReceipt.purchase_order_id == po.id, GoodsReceipt.organization_id == tenant.organization_id).order_by(GoodsReceipt.created_at.desc()))).all())
    bills = list((await session.scalars(select(SupplierBill).where(SupplierBill.purchase_order_id == po.id, SupplierBill.organization_id == tenant.organization_id).order_by(SupplierBill.created_at.desc()))).all())
    return {"purchase_order": po, "items": items, "receipts": receipts, "bills": bills}


@router.put("/api/v1/purchase-orders/{po_id}")
async def update_purchase_order(po_id: UUID, payload: PurchaseOrderInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if po.status != "draft":
        raise HTTPException(409, "Only draft purchase orders can be edited")
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    supplier = await get_supplier(session, tenant.organization_id, payload.supplier_id)
    warehouse = await get_warehouse(session, tenant.organization_id, payload.warehouse_id, payload.branch_id)
    totals, priced = await price_po_lines(session, tenant.organization_id, payload.items, payload.additional_charges)
    po.supplier_id = supplier.id; po.warehouse_id = warehouse.id; po.branch_id = payload.branch_id
    po.order_date = payload.order_date or po.order_date; po.expected_date = payload.expected_date
    po.currency = (payload.currency or supplier.currency or po.currency).upper()
    po.notes = payload.notes; po.terms = payload.terms; po.supplier_name_snapshot = supplier.company_name
    for k, v in totals.items(): setattr(po, k, v)
    await session.execute(PurchaseOrderItem.__table__.delete().where(PurchaseOrderItem.purchase_order_id == po.id, PurchaseOrderItem.organization_id == tenant.organization_id))
    for line in priced:
        session.add(PurchaseOrderItem(organization_id=tenant.organization_id, purchase_order_id=po.id, **line))
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_order.updated", entity_type="purchase_order", entity_id=po.id)
    await _commit(session)
    items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id))).all())
    return _po_payload(po, items)


@router.post("/api/v1/purchase-orders/{po_id}/submit")
async def submit_purchase_order(po_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if po.status != "draft":
        raise HTTPException(409, "Only draft purchase orders can be submitted")
    po.status = "pending_approval"
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_order.submitted", entity_type="purchase_order", entity_id=po.id)
    await _commit(session)
    return po


@router.post("/api/v1/purchase-orders/{po_id}/approve")
async def approve_purchase_order(po_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.approve")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if po.status != "pending_approval":
        raise HTTPException(409, "Only pending purchase orders can be approved")
    po.status = "approved"; po.approved_by = tenant.auth.user.id; po.approved_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_order.approved", entity_type="purchase_order", entity_id=po.id)
    await _commit(session)
    return po


@router.post("/api/v1/purchase-orders/{po_id}/send")
async def send_purchase_order(po_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if po.status != "approved":
        raise HTTPException(409, "Only approved purchase orders can be sent")
    po.status = "sent"; po.sent_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_order.sent", entity_type="purchase_order", entity_id=po.id)
    await _commit(session)
    return po


@router.post("/api/v1/purchase-orders/{po_id}/cancel")
async def cancel_purchase_order(po_id: UUID, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.approve")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if po.status in {"received", "cancelled"}:
        raise HTTPException(409, "Purchase order cannot be cancelled")
    has_receipts = await session.scalar(select(GoodsReceipt.id).where(GoodsReceipt.purchase_order_id == po.id, GoodsReceipt.organization_id == tenant.organization_id))
    if has_receipts:
        raise HTTPException(409, "Cannot cancel a purchase order with posted receipts")
    po.status = "cancelled"; po.cancelled_at = datetime.now(UTC)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_order.cancelled", entity_type="purchase_order", entity_id=po.id)
    await _commit(session)
    return po


@router.get("/api/v1/purchase-orders/{po_id}/pdf")
async def purchase_order_pdf(po_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    po = await _get_po(session, tenant.organization_id, po_id)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id))).all())
    # simple printable HTML-as-PDF fallback avoided; return structured data for frontend print/download generation.
    return {"purchase_order": po, "items": items, "printable": True}


# ---- Goods Receiving ----
@router.get("/api/v1/goods-receipts")
async def list_goods_receipts(organization_id: UUID = Query(), purchase_order_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    q = select(GoodsReceipt).where(GoodsReceipt.organization_id == tenant.organization_id)
    if tenant.branch_id:
        q = q.where(GoodsReceipt.branch_id == tenant.branch_id)
    if purchase_order_id:
        q = q.where(GoodsReceipt.purchase_order_id == purchase_order_id)
    total = await session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list((await session.scalars(q.order_by(GoodsReceipt.created_at.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/purchase-orders/{po_id}/receipts", status_code=201)
async def create_goods_receipt(po_id: UUID, payload: ReceiptInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.receive")), session: AsyncSession = Depends(get_session)):
    prior = await session.scalar(select(GoodsReceipt).where(GoodsReceipt.organization_id == tenant.organization_id, GoodsReceipt.idempotency_key == payload.idempotency_key))
    if prior:
        items = list((await session.scalars(select(GoodsReceiptItem).where(GoodsReceiptItem.goods_receipt_id == prior.id))).all())
        return {"receipt": prior, "items": items}
    po = await _get_po(session, tenant.organization_id, po_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if po.status not in {"approved", "sent", "partially_received"}:
        raise HTTPException(409, "Purchase order is not eligible for receiving")
    po_items = {i.id: i for i in (await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id, PurchaseOrderItem.organization_id == tenant.organization_id).with_for_update())).all()}
    has_override = False
    for line in payload.items:
        po_item = po_items.get(line.purchase_order_item_id)
        if po_item is None:
            raise HTTPException(422, "Receipt line does not belong to this purchase order")
        remaining = qty(po_item.quantity - po_item.received_quantity - po_item.rejected_quantity)
        incoming = qty(line.received_quantity + line.rejected_quantity + line.damaged_quantity + line.missing_quantity)
        if incoming > remaining:
            if not payload.override_reason:
                raise HTTPException(409, "Receiving quantity exceeds remaining order quantity")
            has_override = True
    if has_override:
        # Authorized override: require purchases.approve in same tenant scope.
        from app.auth.dependencies import require_permission as _require
        await _require("purchases.approve")(request=request, auth=tenant.auth, session=session)
    receipt_number = await next_number(session, organization_id=tenant.organization_id, branch_id=po.branch_id, document_type="goods_receipt", prefix="GRN")
    receipt = GoodsReceipt(
        organization_id=tenant.organization_id, branch_id=po.branch_id, purchase_order_id=po.id,
        supplier_id=po.supplier_id, warehouse_id=po.warehouse_id, number=receipt_number,
        idempotency_key=payload.idempotency_key, status="posted", received_at=payload.received_at or datetime.now(UTC),
        received_by=tenant.auth.user.id, notes=payload.notes, override_reason=payload.override_reason,
    )
    session.add(receipt)
    await session.flush()
    created_items = []
    for line in payload.items:
        po_item = po_items[line.purchase_order_item_id]
        if line.location_id:
            from app.models import WarehouseLocation
            loc = await session.scalar(select(WarehouseLocation.id).where(WarehouseLocation.id == line.location_id, WarehouseLocation.organization_id == tenant.organization_id, WarehouseLocation.warehouse_id == po.warehouse_id, WarehouseLocation.is_active.is_(True)))
            if loc is None:
                raise HTTPException(422, "Storage location does not belong to receiving warehouse")
        rec_item = GoodsReceiptItem(
            organization_id=tenant.organization_id, goods_receipt_id=receipt.id, purchase_order_item_id=po_item.id,
            product_id=po_item.product_id, variant_id=po_item.variant_id, warehouse_id=po.warehouse_id,
            location_id=line.location_id, unit_id=po_item.unit_id, received_quantity=line.received_quantity,
            rejected_quantity=line.rejected_quantity, damaged_quantity=line.damaged_quantity, missing_quantity=line.missing_quantity,
            batch_number=line.batch_number, lot_number=line.lot_number, expiry_date=line.expiry_date, notes=line.notes,
        )
        session.add(rec_item)
        await session.flush()
        if line.received_quantity > 0:
            details = {"batch_number": line.batch_number, "lot_number": line.lot_number, "expiry_date": line.expiry_date.isoformat() if line.expiry_date else None}
            await post_movement(
                session, organization_id=tenant.organization_id, warehouse_id=po.warehouse_id,
                product_id=po_item.product_id, variant_id=po_item.variant_id, location_id=line.location_id,
                unit_id=po_item.unit_id, quantity=line.received_quantity, movement_type="stock_receipt",
                idempotency_key=f"grn:{receipt.id}:{rec_item.id}:receipt", user_id=tenant.auth.user.id,
                unit_cost=po_item.unit_price, reference_type="goods_receipt_item", reference_id=rec_item.id,
                notes=f"GRN {receipt.number}",
            )
            mv = await session.scalar(select(StockMovement).where(StockMovement.organization_id == tenant.organization_id, StockMovement.idempotency_key == f"grn:{receipt.id}:{rec_item.id}:receipt"))
            if mv and any(details.values()):
                mv.details = {**(mv.details or {}), **{k: v for k, v in details.items() if v is not None}}
        po_item.received_quantity = qty(po_item.received_quantity + line.received_quantity)
        po_item.rejected_quantity = qty(po_item.rejected_quantity + line.rejected_quantity + line.damaged_quantity + line.missing_quantity)
        created_items.append(rec_item)
    await refresh_po_status(session, po)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="goods_receipt.posted", entity_type="goods_receipt", entity_id=receipt.id, metadata={"number": receipt.number, "purchase_order_id": str(po.id), "override": has_override})
    await _commit(session)
    return {"receipt": receipt, "items": created_items}


# ---- Supplier Bills ----
@router.get("/api/v1/supplier-bills")
async def list_supplier_bills(organization_id: UUID = Query(), status: str | None = None, supplier_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    q = select(SupplierBill).where(SupplierBill.organization_id == tenant.organization_id)
    if tenant.branch_id: q = q.where(SupplierBill.branch_id == tenant.branch_id)
    if status: q = q.where(SupplierBill.status == status)
    if supplier_id: q = q.where(SupplierBill.supplier_id == supplier_id)
    total = await session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list((await session.scalars(q.order_by(SupplierBill.created_at.desc()).offset(offset).limit(limit))).all())
    for b in rows:
        await refresh_bill_status(session, b)
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


async def _bill_from_po(session, po: PurchaseOrder, payload: SupplierBillInput):
    po_items = list((await session.scalars(select(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id == po.id, PurchaseOrderItem.organization_id == po.organization_id))).all())
    billed = {r[0]: r[1] for r in (await session.execute(select(SupplierBillItem.purchase_order_item_id, func.coalesce(func.sum(SupplierBillItem.quantity), 0)).join(SupplierBill, SupplierBill.id == SupplierBillItem.supplier_bill_id).where(SupplierBill.organization_id == po.organization_id, SupplierBill.purchase_order_id == po.id, SupplierBill.status != "cancelled", SupplierBillItem.purchase_order_item_id.is_not(None)).group_by(SupplierBillItem.purchase_order_item_id))).all()}
    items = []
    subtotal = tax_total = discount_total = Decimal("0")
    for item in po_items:
        remaining = qty(item.received_quantity - Decimal(str(billed.get(item.id, 0))))
        if remaining <= 0:
            continue
        line_sub = money(remaining * item.unit_price - (item.discount_amount * (remaining / item.quantity) if item.quantity else 0))
        line_tax = money(line_sub * item.tax_rate / Decimal("100"))
        line_total = money(line_sub + line_tax)
        subtotal += line_sub; tax_total += line_tax; discount_total += money(item.discount_amount * (remaining / item.quantity) if item.quantity else 0)
        items.append(SupplierBillItem(organization_id=po.organization_id, purchase_order_item_id=item.id, product_id=item.product_id, variant_id=item.variant_id, description_snapshot=item.product_name_snapshot, quantity=remaining, unit_price=item.unit_price, discount_amount=money(item.discount_amount * (remaining / item.quantity) if item.quantity else 0), tax_rate=item.tax_rate, tax_amount=line_tax, line_total=line_total))
    if not items:
        raise HTTPException(409, "No received quantity is available for billing")
    grand = money(subtotal + tax_total + money(payload.additional_charges))
    return items, {"subtotal": money(subtotal), "discount_total": money(discount_total), "tax_total": money(tax_total), "additional_charges": money(payload.additional_charges), "grand_total": grand}


@router.post("/api/v1/supplier-bills", status_code=201)
async def create_supplier_bill(payload: SupplierBillInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.create")), session: AsyncSession = Depends(get_session)):
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    prior = await session.scalar(select(SupplierBill).where(SupplierBill.organization_id == tenant.organization_id, SupplierBill.idempotency_key == payload.idempotency_key))
    if prior:
        items = list((await session.scalars(select(SupplierBillItem).where(SupplierBillItem.supplier_bill_id == prior.id))).all())
        return {"bill": prior, "items": items, "duplicate_warning": False}
    po = None
    supplier_id = payload.supplier_id
    branch_id = payload.branch_id
    currency = (payload.currency or "USD").upper()
    if payload.purchase_order_id:
        po = await _get_po(session, tenant.organization_id, payload.purchase_order_id)
        ensure_branch_scope(tenant.branch_id, po.branch_id)
        supplier_id = po.supplier_id; branch_id = po.branch_id; currency = po.currency
    if not supplier_id:
        raise HTTPException(422, "supplier_id is required")
    supplier = await get_supplier(session, tenant.organization_id, supplier_id)
    duplicate = await session.scalar(select(SupplierBill).where(SupplierBill.organization_id == tenant.organization_id, SupplierBill.supplier_id == supplier.id, func.lower(SupplierBill.supplier_invoice_number) == payload.supplier_invoice_number.strip().lower(), SupplierBill.status != "cancelled"))
    duplicate_warning = duplicate is not None
    await validate_branch(session, tenant.organization_id, branch_id)
    number = await next_number(session, organization_id=tenant.organization_id, branch_id=branch_id, document_type="supplier_bill", prefix="BILL")
    if po and not payload.items:
        bill_items, totals = await _bill_from_po(session, po, payload)
    else:
        if not payload.items:
            raise HTTPException(422, "items are required when not billing from a purchase order")
        subtotal = tax_total = discount_total = Decimal("0")
        bill_items = []
        for line in payload.items:
            line_sub = money(line.quantity * line.unit_price - line.discount_amount)
            line_tax = money(line_sub * line.tax_rate / Decimal("100"))
            line_total = money(line_sub + line_tax)
            subtotal += line_sub; tax_total += line_tax; discount_total += money(line.discount_amount)
            bill_items.append(SupplierBillItem(organization_id=tenant.organization_id, product_id=line.product_id, variant_id=line.variant_id, purchase_order_item_id=line.purchase_order_item_id, description_snapshot=line.description, quantity=line.quantity, unit_price=line.unit_price, discount_amount=money(line.discount_amount), tax_rate=line.tax_rate, tax_amount=line_tax, line_total=line_total))
        totals = {"subtotal": money(subtotal), "discount_total": money(discount_total), "tax_total": money(tax_total), "additional_charges": money(payload.additional_charges), "grand_total": money(subtotal + tax_total + money(payload.additional_charges))}
    bill = SupplierBill(
        organization_id=tenant.organization_id, branch_id=branch_id, supplier_id=supplier.id,
        purchase_order_id=po.id if po else None, number=number, idempotency_key=payload.idempotency_key,
        supplier_invoice_number=payload.supplier_invoice_number.strip(), supplier_invoice_date=payload.supplier_invoice_date,
        due_date=payload.due_date, currency=currency, status="draft", notes=payload.notes, created_by=tenant.auth.user.id, **totals,
    )
    session.add(bill)
    await session.flush()
    for item in bill_items:
        item.supplier_bill_id = bill.id
        session.add(item)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier_bill.created", entity_type="supplier_bill", entity_id=bill.id, metadata={"number": number, "duplicate_warning": duplicate_warning})
    await _commit(session)
    return {"bill": bill, "items": bill_items, "duplicate_warning": duplicate_warning}


@router.post("/api/v1/supplier-bills/{bill_id}/post")
async def post_supplier_bill(bill_id: UUID, payload: BillPostInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.approve")), session: AsyncSession = Depends(get_session)):
    bill = await session.scalar(select(SupplierBill).where(SupplierBill.id == bill_id, SupplierBill.organization_id == tenant.organization_id).with_for_update())
    if bill is None:
        raise HTTPException(404, "Supplier bill not found")
    ensure_branch_scope(tenant.branch_id, bill.branch_id)
    if bill.status != "draft":
        raise HTTPException(409, "Only draft bills can be posted")
    duplicate = await session.scalar(select(SupplierBill.id).where(SupplierBill.organization_id == tenant.organization_id, SupplierBill.supplier_id == bill.supplier_id, func.lower(SupplierBill.supplier_invoice_number) == bill.supplier_invoice_number.lower(), SupplierBill.id != bill.id, SupplierBill.status != "cancelled"))
    if duplicate and not payload.confirm_duplicate:
        raise HTTPException(409, "Potential duplicate supplier invoice detected; confirm to post")
    bill.status = "posted"; bill.posted_at = datetime.now(UTC)
    await refresh_bill_status(session, bill)
    record_payable_posting(session, organization_id=tenant.organization_id, entity_type="supplier_bill", entity_id=bill.id, amount=bill.grand_total, direction="post", details={"user_id": tenant.auth.user.id, "currency": bill.currency, "supplier_id": str(bill.supplier_id), "bill_number": bill.number})
    await auto_post_supplier_bill(session, bill, tenant.auth.user.id)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier_bill.posted", entity_type="supplier_bill", entity_id=bill.id, metadata={"duplicate_confirmed": payload.confirm_duplicate})
    await _commit(session)
    return bill


@router.get("/api/v1/supplier-bills/{bill_id}")
async def get_supplier_bill(bill_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    bill = await session.scalar(select(SupplierBill).where(SupplierBill.id == bill_id, SupplierBill.organization_id == tenant.organization_id))
    if bill is None:
        raise HTTPException(404, "Supplier bill not found")
    ensure_branch_scope(tenant.branch_id, bill.branch_id)
    await refresh_bill_status(session, bill)
    items = list((await session.scalars(select(SupplierBillItem).where(SupplierBillItem.supplier_bill_id == bill.id))).all())
    allocations = list((await session.scalars(select(SupplierPaymentAllocation).where(SupplierPaymentAllocation.supplier_bill_id == bill.id, SupplierPaymentAllocation.organization_id == tenant.organization_id))).all())
    return {"bill": bill, "items": items, "allocations": allocations, "outstanding_amount": money(bill.grand_total - bill.paid_amount)}


# ---- Supplier Payments ----
@router.get("/api/v1/supplier-payments")
async def list_supplier_payments(organization_id: UUID = Query(), supplier_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    q = select(SupplierPayment).where(SupplierPayment.organization_id == tenant.organization_id)
    if tenant.branch_id: q = q.where(SupplierPayment.branch_id == tenant.branch_id)
    if supplier_id: q = q.where(SupplierPayment.supplier_id == supplier_id)
    total = await session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list((await session.scalars(q.order_by(SupplierPayment.created_at.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/supplier-payments", status_code=201)
async def create_supplier_payment(payload: SupplierPaymentInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.pay")), session: AsyncSession = Depends(get_session)):
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    prior = await session.scalar(select(SupplierPayment).where(SupplierPayment.organization_id == tenant.organization_id, SupplierPayment.idempotency_key == payload.idempotency_key))
    if prior:
        allocs = list((await session.scalars(select(SupplierPaymentAllocation).where(SupplierPaymentAllocation.supplier_payment_id == prior.id))).all())
        return {"payment": prior, "allocations": allocs}
    supplier = await get_supplier(session, tenant.organization_id, payload.supplier_id)
    await validate_branch(session, tenant.organization_id, payload.branch_id)
    alloc_total = money(sum((a.amount for a in payload.allocations), Decimal("0")))
    if alloc_total > money(payload.amount):
        raise HTTPException(422, "Allocated amount exceeds payment amount")
    number = await next_number(session, organization_id=tenant.organization_id, branch_id=payload.branch_id, document_type="supplier_payment", prefix="SPAY")
    payment = SupplierPayment(
        organization_id=tenant.organization_id, branch_id=payload.branch_id, supplier_id=supplier.id, number=number,
        idempotency_key=payload.idempotency_key, status="posted", payment_date=payload.payment_date or date.today(),
        currency=supplier.currency, amount=money(payload.amount), allocated_amount=alloc_total,
        payment_method=payload.payment_method, reference=payload.reference, notes=payload.notes, created_by=tenant.auth.user.id,
    )
    session.add(payment)
    await session.flush()
    allocs = []
    for alloc in payload.allocations:
        bill = await session.scalar(select(SupplierBill).where(SupplierBill.id == alloc.supplier_bill_id, SupplierBill.organization_id == tenant.organization_id).with_for_update())
        if bill is None or bill.supplier_id != supplier.id:
            raise HTTPException(422, "Supplier bill is invalid for this payment")
        if bill.status not in {"posted", "partially_paid", "overdue"}:
            raise HTTPException(409, "Supplier bill is not payable in its current status")
        await refresh_bill_status(session, bill)
        outstanding = money(bill.grand_total - bill.paid_amount)
        if money(alloc.amount) > outstanding:
            raise HTTPException(409, "Allocation exceeds bill outstanding balance")
        rec = SupplierPaymentAllocation(organization_id=tenant.organization_id, supplier_payment_id=payment.id, supplier_bill_id=bill.id, amount=money(alloc.amount))
        session.add(rec); allocs.append(rec)
        await session.flush()
        await refresh_bill_status(session, bill)
        record_payable_posting(session, organization_id=tenant.organization_id, entity_type="supplier_bill", entity_id=bill.id, amount=alloc.amount, direction="payment", details={"user_id": tenant.auth.user.id, "currency": payment.currency, "payment_id": str(payment.id), "payment_number": payment.number})
    await auto_post_supplier_payment(session, payment, money(sum((a.amount for a in allocs), Decimal("0"))), tenant.auth.user.id)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier_payment.posted", entity_type="supplier_payment", entity_id=payment.id, metadata={"number": number, "amount": str(payment.amount)})
    await _commit(session)
    return {"payment": payment, "allocations": allocs}


# ---- Purchase Returns ----
@router.get("/api/v1/purchase-returns")
async def list_purchase_returns(organization_id: UUID = Query(), supplier_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    q = select(PurchaseReturn).where(PurchaseReturn.organization_id == tenant.organization_id)
    if tenant.branch_id: q = q.where(PurchaseReturn.branch_id == tenant.branch_id)
    if supplier_id: q = q.where(PurchaseReturn.supplier_id == supplier_id)
    total = await session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list((await session.scalars(q.order_by(PurchaseReturn.created_at.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/purchase-returns", status_code=201)
async def create_purchase_return(payload: PurchaseReturnInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.return")), session: AsyncSession = Depends(get_session)):
    ensure_branch_scope(tenant.branch_id, payload.branch_id)
    prior = await session.scalar(select(PurchaseReturn).where(PurchaseReturn.organization_id == tenant.organization_id, PurchaseReturn.idempotency_key == payload.idempotency_key))
    if prior:
        items = list((await session.scalars(select(PurchaseReturnItem).where(PurchaseReturnItem.purchase_return_id == prior.id))).all())
        return {"purchase_return": prior, "items": items}
    po = await _get_po(session, tenant.organization_id, payload.purchase_order_id, for_update=True)
    ensure_branch_scope(tenant.branch_id, po.branch_id)
    if payload.goods_receipt_id:
        gr = await session.scalar(select(GoodsReceipt).where(GoodsReceipt.id == payload.goods_receipt_id, GoodsReceipt.organization_id == tenant.organization_id, GoodsReceipt.purchase_order_id == po.id))
        if gr is None:
            raise HTTPException(422, "Goods receipt does not belong to this purchase order")
    supplier = await get_supplier(session, tenant.organization_id, po.supplier_id)
    number = await next_number(session, organization_id=tenant.organization_id, branch_id=po.branch_id, document_type="purchase_return", prefix="PRET")
    pr = PurchaseReturn(
        organization_id=tenant.organization_id, branch_id=po.branch_id, supplier_id=po.supplier_id,
        purchase_order_id=po.id, goods_receipt_id=payload.goods_receipt_id, number=number,
        idempotency_key=payload.idempotency_key, status="posted", return_date=payload.return_date or date.today(),
        currency=po.currency, credit_note_number=payload.credit_note_number, reason=payload.reason,
        created_by=tenant.auth.user.id, posted_at=datetime.now(UTC),
    )
    session.add(pr)
    await session.flush()
    total = Decimal("0")
    created = []
    for line in payload.items:
        po_item = await session.scalar(select(PurchaseOrderItem).where(PurchaseOrderItem.id == line.purchase_order_item_id, PurchaseOrderItem.purchase_order_id == po.id, PurchaseOrderItem.organization_id == tenant.organization_id).with_for_update())
        if po_item is None:
            raise HTTPException(422, "Purchase order item is invalid")
        # Cannot return more than received-previously_returned
        returned_qty = await session.scalar(select(func.coalesce(func.sum(PurchaseReturnItem.quantity), 0)).join(PurchaseReturn, PurchaseReturn.id == PurchaseReturnItem.purchase_return_id).where(PurchaseReturnItem.organization_id == tenant.organization_id, PurchaseReturnItem.purchase_order_item_id == po_item.id, PurchaseReturn.status != "cancelled")) or Decimal("0")
        returnable = qty(po_item.received_quantity - Decimal(str(returned_qty)))
        if qty(line.quantity) > returnable:
            raise HTTPException(409, "Return quantity exceeds returnable received quantity")
        gr_item = None
        location_id = None
        if line.goods_receipt_item_id:
            gr_item = await session.scalar(select(GoodsReceiptItem).where(GoodsReceiptItem.id == line.goods_receipt_item_id, GoodsReceiptItem.organization_id == tenant.organization_id, GoodsReceiptItem.purchase_order_item_id == po_item.id))
            if gr_item is None:
                raise HTTPException(422, "Goods receipt item is invalid")
            location_id = gr_item.location_id
        line_total = money(line.quantity * po_item.unit_price)
        total += line_total
        item = PurchaseReturnItem(
            organization_id=tenant.organization_id, purchase_return_id=pr.id, purchase_order_item_id=po_item.id,
            goods_receipt_item_id=line.goods_receipt_item_id, product_id=po_item.product_id, variant_id=po_item.variant_id,
            warehouse_id=po.warehouse_id, location_id=location_id, unit_id=po_item.unit_id,
            quantity=line.quantity, unit_price=po_item.unit_price, line_total=line_total, reason=line.reason,
        )
        session.add(item)
        await session.flush()
        await post_movement(
            session, organization_id=tenant.organization_id, warehouse_id=po.warehouse_id,
            product_id=po_item.product_id, variant_id=po_item.variant_id, location_id=location_id,
            unit_id=po_item.unit_id, quantity=line.quantity, movement_type="stock_issue",
            stock_sign=-1,
            idempotency_key=f"purchase-return:{pr.id}:{item.id}:issue", user_id=tenant.auth.user.id,
            reference_type="purchase_return_item", reference_id=item.id, notes=f"Purchase return {pr.number}",
        )
        created.append(item)
    pr.total_amount = money(total)
    if pr.credit_note_number:
        pr.status = "credited"
    record_payable_posting(session, organization_id=tenant.organization_id, entity_type="purchase_return", entity_id=pr.id, amount=pr.total_amount, direction="credit", details={"user_id": tenant.auth.user.id, "currency": pr.currency, "supplier_id": str(pr.supplier_id), "return_number": pr.number, "credit_note_number": pr.credit_note_number})
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="purchase_return.posted", entity_type="purchase_return", entity_id=pr.id, metadata={"number": pr.number, "total": str(pr.total_amount)})
    await _commit(session)
    return {"purchase_return": pr, "items": created}


# ---- Supplier Performance / Reports ----
@router.get("/api/v1/purchasing/reports/supplier-performance")
async def supplier_performance(organization_id: UUID = Query(), supplier_id: UUID | None = None, tenant: TenantAuthorizationContext = Depends(require_permission("purchases.reports.read")), session: AsyncSession = Depends(get_session)):
    supplier_q = select(Supplier).where(Supplier.organization_id == tenant.organization_id, Supplier.archived_at.is_(None))
    if supplier_id:
        supplier_q = supplier_q.where(Supplier.id == supplier_id)
    suppliers = list((await session.scalars(supplier_q.order_by(Supplier.company_name))).all())
    out = []
    for s in suppliers:
        po_rows = list((await session.scalars(select(PurchaseOrder).where(PurchaseOrder.organization_id == tenant.organization_id, PurchaseOrder.supplier_id == s.id, PurchaseOrder.status != "cancelled"))).all())
        total_purchases = money(sum((p.grand_total for p in po_rows), Decimal("0")))
        bills = list((await session.scalars(select(SupplierBill).where(SupplierBill.organization_id == tenant.organization_id, SupplierBill.supplier_id == s.id, SupplierBill.status != "cancelled"))).all())
        for b in bills:
            await refresh_bill_status(session, b)
        outstanding = money(sum((b.grand_total - b.paid_amount for b in bills if b.status in {"posted","partially_paid","overdue"}), Decimal("0")))
        receipts = list((await session.scalars(select(GoodsReceipt).where(GoodsReceipt.organization_id == tenant.organization_id, GoodsReceipt.supplier_id == s.id))).all())
        delivery_deltas = []
        on_time = on_time_total = 0
        rejected_qty = damaged_qty = Decimal("0")
        for r in receipts:
            po = next((p for p in po_rows if p.id == r.purchase_order_id), None)
            if po and po.expected_date:
                on_time_total += 1
                if r.received_at.date() <= po.expected_date:
                    on_time += 1
            if po:
                delivery_deltas.append((r.received_at.date() - po.order_date).days)
            rec_items = list((await session.scalars(select(GoodsReceiptItem).where(GoodsReceiptItem.goods_receipt_id == r.id))).all())
            for ri in rec_items:
                rejected_qty += ri.rejected_quantity
                damaged_qty += ri.damaged_quantity
        avg_delivery = (sum(delivery_deltas) / len(delivery_deltas)) if delivery_deltas else None
        on_time_rate = (on_time / on_time_total * 100) if on_time_total else None
        price_history = list((await session.execute(select(PurchaseOrderItem.sku_snapshot, PurchaseOrderItem.unit_price, PurchaseOrder.order_date).join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.purchase_order_id).where(PurchaseOrder.organization_id == tenant.organization_id, PurchaseOrder.supplier_id == s.id).order_by(PurchaseOrder.order_date.desc()).limit(20))).all())
        transactions = [{"type": "purchase_order", "id": str(p.id), "number": p.number, "date": p.order_date.isoformat(), "amount": str(p.grand_total), "status": p.status} for p in po_rows[:20]]
        out.append({
            "supplier_id": s.id, "supplier_name": s.company_name, "total_purchases": total_purchases,
            "outstanding_balance": outstanding, "average_delivery_days": avg_delivery,
            "on_time_delivery_rate": on_time_rate, "rejected_quantity": qty(rejected_qty),
            "damaged_quantity": qty(damaged_qty),
            "price_history": [{"sku": r[0], "unit_price": str(r[1]), "date": r[2].isoformat()} for r in price_history],
            "recent_transactions": transactions,
        })
    return {"items": out}


@router.get("/api/v1/purchasing/dashboard")
async def purchasing_dashboard(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("purchases.read")), session: AsyncSession = Depends(get_session)):
    org = tenant.organization_id
    po_count = await session.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.organization_id == org)) or 0
    open_pos = await session.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.organization_id == org, PurchaseOrder.status.in_(["approved","sent","partially_received"]))) or 0
    pending_reqs = await session.scalar(select(func.count()).select_from(PurchaseRequisition).where(PurchaseRequisition.organization_id == org, PurchaseRequisition.status == "submitted")) or 0
    bills = list((await session.scalars(select(SupplierBill).where(SupplierBill.organization_id == org, SupplierBill.status.in_(["posted","partially_paid","overdue"])))).all())
    for b in bills: await refresh_bill_status(session, b)
    outstanding = money(sum((b.grand_total - b.paid_amount for b in bills), Decimal("0")))
    return {"purchase_orders": po_count, "open_purchase_orders": open_pos, "pending_requisitions": pending_reqs, "outstanding_payables": outstanding}
