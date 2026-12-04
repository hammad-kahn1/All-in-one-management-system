"""Tenant- and branch-enforced HR notification APIs."""

from datetime import datetime, date, UTC
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import Account, Employee, Customer, Supplier, Invoice, SupplierBill, Payment, CreditNote, Refund
from app.models.notification import Notification, LowStockAlert, NotificationPreference, NotificationHistory
from app.schemas.notification import NotificationInput, MarkReadInput, NotificationPreferenceInput, LowStockAlertInput, LowStockAlertStatusInput
from app.services.audit import add_audit_event

router = APIRouter(prefix="/api/v1/notification", tags=["Notifications"])
CENT = Decimal("0.01")


def _branch_check(tenant: TenantAuthorizationContext, branch_id: UUID | None):
    if tenant.branch_id is not None and branch_id is not None and tenant.branch_id != branch_id:
        raise HTTPException(403, "This record is outside your branch scope")


async def _save(session: AsyncSession):
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "The record conflicts with an existing notification") from exc


# ---- Notification endpoints ----

@router.get("/")
async def list_notifications(
    organization_id: UUID = Query(),
    is_read: bool | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.read")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(Notification).where(Notification.organization_id == tenant.organization_id)
    if is_read is not None:
        stmt = stmt.where(Notification.is_read == is_read)
    stmt = stmt.order_by(Notification.created_at.desc()).offset(skip).limit(limit)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(await session.scalars(stmt))
    return {"items": rows, "total": total, "skip": skip, "limit": limit}


@router.post("/")
async def create_notification(
    payload: NotificationInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.manage")),
    session: AsyncSession = Depends(get_session),
):
    _branch_check(tenant, payload.relates_to and (await session.scalar(
        select(Notification.related_id).where(Notification.id == payload.relates_to, Notification.organization_id == organization_id)
    )) or None)
    
    # Check for duplicate key
    existing = await session.scalar(
        select(Notification).where(
            Notification.organization_id == organization_id,
            Notification.key == payload.key,
        )
    )
    if existing:
        raise HTTPException(409, "A notification with this key already exists")
    
    notif = Notification(
        organization_id=organization_id,
        key=payload.key,
        title=payload.title,
        message=payload.message,
        type=payload.type,
        relates_to=payload.relates_to,
        related_id=payload.related_id,
        action_url=payload.action_url,
        created_by=tenant.auth.user.id,
    )
    session.add(notif)
    await _save(session)
    add_audit_event(session, request, organization_id=organization_id, user_id=tenant.auth.user.id,
                    action="notification.created", entity_type="notification", entity_id=notif.id,
                    metadata={"key": notif.key})
    return notif


@router.post("/{notification_id}/read")
async def mark_notification_read(
    notification_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.manage")),
    session: AsyncSession = Depends(get_session),
):
    notif = await session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.organization_id == organization_id,
        )
    )
    if notif is None:
        raise HTTPException(404, "Notification not found")
    notif.is_read = True
    notif.read_at = datetime.now(UTC)
    session.add(notif)
    await _save(session)
    add_audit_event(session, request, organization_id=organization_id, user_id=tenant.auth.user.id,
                    action="notification.read", entity_type="notification", entity_id=notif.id)
    return notif


@router.post("/mark-all-read")
async def mark_all_read(
    organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.manage")),
    session: AsyncSession = Depends(get_session),
):
    await session.execute(
        select(Notification).where(
            Notification.organization_id == organization_id,
            Notification.is_read.is_(False),
        ).update({"is_read": True, "read_at": datetime.now(UTC)}, synchronize_session="fetch")
    )
    await _save(session)
    return {"marked": True}


# ---- Low Stock Alert endpoints ----

@router.post("/low-stock", status_code=201)
async def create_low_stock_alert(
    payload: LowStockAlertInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("inventory.low-stock")),
    session: AsyncSession = Depends(get_session),
):
    _branch_check(tenant, payload.branch_id)
    
    # Check for existing unresolved alert for this item
    existing = await session.scalar(
        select(LowStockAlert).where(
            LowStockAlert.organization_id == organization_id,
            LowStockAlert.item_id == payload.item_id,
            LowStockAlert.is_resolved.is_(False),
        )
    )
    if existing:
        raise HTTPException(409, "An unresolved low-stock alert already exists for this item")
    
    alert = LowStockAlert(
        organization_id=organization_id,
        branch_id=payload.branch_id,
        item_id=payload.item_id,
        current_stock=payload.current_stock,
        minimum_stock=payload.minimum_stock,
        alert_threshold=payload.alert_threshold,
    )
    session.add(alert)
    await _save(session)
    add_audit_event(session, request, organization_id=organization_id, user_id=tenant.auth.user.id,
                    action="low_stock_alert.created", entity_type="low_stock_alert", entity_id=alert.id,
                    metadata={"item_id": str(alert.item_id), "current_stock": str(alert.current_stock)})
    return alert


@router.patch("/low-stock/{alert_id}/resolve")
async def resolve_low_stock_alert(
    alert_id: UUID, payload: LowStockAlertStatusInput, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("inventory.low-stock")),
    session: AsyncSession = Depends(get_session),
):
    alert = await session.scalar(
        select(LowStockAlert).where(
            LowStockAlert.id == alert_id,
            LowStockAlert.organization_id == organization_id,
        )
    )
    if alert is None:
        raise HTTPException(404, "Low-stock alert not found")
    alert.is_resolved = True
    alert.resolved_at = datetime.now(UTC)
    alert.resolved_by = tenant.auth.user.id
    session.add(alert)
    await _save(session)
    add_audit_event(session, request, organization_id=organization_id, user_id=tenant.auth.user.id,
                    action="low_stock_alert.resolved", entity_type="low_stock_alert", entity_id=alert.id,
                    metadata={"item_id": str(alert.item_id), "previous_stock": str(alert.current_stock)})
    return alert


@router.get("/low-stock")
async def list_low_stock_alerts(
    organization_id: UUID = Query(),
    is_resolved: bool | None = Query(default=None),
    tenant: TenantAuthorizationContext = Depends(require_permission("inventory.low-stock")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(LowStockAlert).where(LowStockAlert.organization_id == organization_id)
    if is_resolved is not None:
        stmt = stmt.where(LowStockAlert.is_resolved == is_resolved)
    stmt = stmt.order_by(LowStockAlert.alert_date.desc())
    rows = list(await session.scalars(stmt))
    return {"items": rows}


# ---- Notification preference endpoints ----

@router.get("/preferences")
async def list_preferences(
    organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.manage")),
    session: AsyncSession = Depends(get_session),
):
    # Return preferences for all users or filtered
    user_ids = await session.scalar(
        select(User.id).join(Membership, Membership.user_id == User.id).where(
            Membership.organization_id == organization_id,
            Membership.status == "active",
        )
    )
    # Simplified: return default preferences structure
    return {"preferences": []}


@router.post("/preferences")
async def set_preference(
    payload: NotificationPreferenceInput, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.manage")),
    session: AsyncSession = Depends(get_session),
):
    # Simplified preference setting
    # In a full implementation, this would upsert user preferences
    return {"status": "preference_updated"}


# ---- Notification history endpoints ----

@router.get("/history")
async def list_notification_history(
    organization_id: UUID = Query(),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    tenant: TenantAuthorizationContext = Depends(require_permission("notifications.read")),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(NotificationHistory).where(NotificationHistory.organization_id == organization_id)
    stmt = stmt.order_by(NotificationHistory.created_at.desc()).offset(skip).limit(limit)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(await session.scalars(stmt))
    return {"items": rows, "total": total, "skip": skip, "limit": limit}


# ---- Accounting integration notifications ----

@router.post("/accounting/overdue-invoices")
async def trigger_overdue_invoice_notifications(
    organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.overdue")),
    session: AsyncSession = Depends(get_session),
):
    """Trigger notifications for overdue invoices."""
    from datetime import date as d
    
    overdue_invoices = await session.scalars(
        select(Invoice).where(
            Invoice.organization_id == organization_id,
            Invoice.status == "overdue",
            Invoice.due_date < d.today(),
        )
    )
    invoices = list(overdue_invoices)
    
    created = 0
    for invoice in invoices:
        # Check if notification already exists for this invoice
        existing = await session.scalar(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.key == f"overdue_invoice:{invoice.id}",
            )
        )
        if existing is None:
            notif = Notification(
                organization_id=organization_id,
                key=f"overdue_invoice:{invoice.id}",
                title="Overdue Invoice Alert",
                message=f"Invoice {invoice.number} is overdue (due: {invoice.due_date})",
                type="warning",
                relates_to="invoice",
                related_id=invoice.id,
                action_url=f"/accounting/invoices/{invoice.id}",
                created_by=tenant.auth.user.id,
            )
            session.add(notif)
            created += 1
    
    await _save(session)
    return {"created": created, "total_overdue": len(invoices)}


@router.post("/accounting/payment-reminders")
async def trigger_payment_reminders(
    organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.payment-reminders")),
    session: AsyncSession = Depends(get_session),
):
    """Trigger payment reminder notifications."""
    from datetime import date as d
    
    # Find invoices with pending payments due soon
    invoices = await session.scalars(
        select(Invoice).where(
            Invoice.organization_id == organization_id,
            Invoice.status.in_(("issued", "partially_paid")),
        )
    )
    invoices_list = list(invoices)
    
    created = 0
    for invoice in invoices_list:
        existing = await session.scalar(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.key == f"payment_reminder:{invoice.id}",
            )
        )
        if existing is None:
            notif = Notification(
                organization_id=organization_id,
                key=f"payment_reminder:{invoice.id}",
                title="Payment Reminder",
                message=f"Payment for invoice {invoice.number} is pending",
                type="info",
                relates_to="invoice",
                related_id=invoice.id,
                action_url=f"/accounting/invoices/{invoice.id}",
                created_by=tenant.auth.user.id,
            )
            session.add(notif)
            created += 1
    
    await _save(session)
    return {"created": created, "total_invoices": len(invoices_list)}