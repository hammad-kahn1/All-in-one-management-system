"""Tenant-scoped customer and supplier CRM APIs."""

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import (
    AuditLog, Customer, CustomerAddress, CustomerCategory, CustomerContact, CustomerNote,
    Organization, Supplier, SupplierAddress, SupplierCategory, SupplierContact, SupplierNote, User,
)
from app.schemas.admin import AuditLogPage, AuditLogResponse
from app.schemas.crm import (
    AddressCreate, AddressResponse, CategoryCreate, CategoryResponse,
    ContactCreate, ContactResponse, CustomerCreate, CustomerResponse,
    EntityPage, ImportResult, NoteCreate, NoteResponse, SupplierCreate, SupplierResponse,
)
from app.services.audit import add_audit_event

router = APIRouter(tags=["customer and supplier CRM"])
MAX_PAGE_SIZE = 100
MAX_IMPORT_BYTES = 2_000_000


def _org_lock(organization_id: uuid.UUID):
    return select(Organization.id).where(Organization.id == organization_id).with_for_update()


def _code(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16].upper()}"


async def _validate_category(session: AsyncSession, category_id: uuid.UUID | None, organization_id: uuid.UUID, model: type) -> None:
    if category_id is None:
        return
    if await session.scalar(select(model.id).where(model.id == category_id, model.organization_id == organization_id)) is None:
        raise HTTPException(status_code=422, detail="Category does not belong to this organization")


async def _check_email(session: AsyncSession, model: type, email: str | None, organization_id: uuid.UUID, exclude_id: uuid.UUID | None = None) -> None:
    if email is None:
        return
    query = select(model.id).where(model.organization_id == organization_id, func.lower(model.email) == email.casefold())
    if exclude_id:
        query = query.where(model.id != exclude_id)
    if await session.scalar(query.limit(1)) is not None:
        raise HTTPException(status_code=409, detail="A record with this email already exists in this organization")


def _payload_values(payload: CustomerCreate | SupplierCreate) -> dict[str, Any]:
    values = payload.model_dump()
    if values.get("website"):
        values["website"] = str(values["website"])
    return values


async def _entity_activity(session: AsyncSession, organization_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> AuditLogPage:
    query = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id).where(
        AuditLog.organization_id == organization_id,
        AuditLog.entity_type == entity_type,
        AuditLog.entity_id == entity_id,
    ).order_by(AuditLog.created_at.desc()).limit(100)
    rows = (await session.execute(query)).all()
    items = []
    for event, name in rows:
        items.append(AuditLogResponse(
            id=event.id, user_id=event.user_id, user_name=name, action=event.action,
            entity_type=event.entity_type, entity_id=event.entity_id, metadata=event.event_metadata,
            ip_address=str(event.ip_address) if event.ip_address else None, created_at=event.created_at,
        ))
    return AuditLogPage(items=items, total=len(items), offset=0, limit=100)


def _list_query(model: type, organization_id: uuid.UUID, *, search: str | None, category_id: uuid.UUID | None, status_filter: str | None, include_archived: bool, sort: str, order: str):
    allowed_sort = {"code", "email", "status", "created_at", "updated_at"}
    if hasattr(model, "company_name"):
        allowed_sort.add("company_name")
    if model is Customer:
        allowed_sort.add("full_name")
    if sort not in allowed_sort:
        raise HTTPException(status_code=422, detail="Unsupported sort field")
    if order not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="Sort order must be asc or desc")
    statement = select(model).where(model.organization_id == organization_id)
    if not include_archived:
        statement = statement.where(model.archived_at.is_(None))
    if status_filter:
        statement = statement.where(model.status == status_filter)
    if category_id:
        statement = statement.where(model.category_id == category_id)
    if search:
        pattern = f"%{search.strip()}%"
        fields = [model.code, model.email, model.phone]
        if model is Customer:
            fields.extend([model.full_name, model.company_name, model.tax_identification_number])
        else:
            fields.extend([model.company_name, model.contact_person, model.tax_identification_number])
        statement = statement.where(or_(*(field.ilike(pattern) for field in fields)))
    sort_column = getattr(model, sort)
    if order == "desc":
        sort_column = sort_column.desc()
    return statement.order_by(sort_column, model.id)


async def _page(session: AsyncSession, statement, model: type, offset: int, limit: int) -> EntityPage:
    total = await session.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    rows = list((await session.scalars(statement.offset(offset).limit(limit))).all())
    response = CustomerResponse if model is Customer else SupplierResponse
    return EntityPage(items=[response.model_validate(item) for item in rows], total=total, offset=offset, limit=limit)


# Category endpoints are organization-scoped and use the same tenant permission checks.
@router.get("/api/v1/customers/categories", response_model=list[CategoryResponse])
async def customer_categories(
    organization_id: uuid.UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("customers.read")),
    session: AsyncSession = Depends(get_session),
):
    return list((await session.scalars(select(CustomerCategory).where(CustomerCategory.organization_id == tenant.organization_id).order_by(CustomerCategory.name))).all())


@router.post("/api/v1/customers/categories", response_model=CategoryResponse, status_code=201)
async def create_customer_category(payload: CategoryCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.create")), session: AsyncSession = Depends(get_session)):
    try:
        async with session.begin_nested():
            category = CustomerCategory(organization_id=tenant.organization_id, **payload.model_dump())
            session.add(category)
            await session.flush()
            add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="customer_category.created", entity_type="customer_category", entity_id=category.id)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A category with this name already exists") from None
    return category


@router.put("/api/v1/customers/categories/{category_id:uuid}", response_model=CategoryResponse)
async def update_customer_category(category_id: uuid.UUID, payload: CategoryCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.update")), session: AsyncSession = Depends(get_session)):
    category = await _get_entity(session, CustomerCategory, category_id, tenant.organization_id)
    category.name = payload.name
    category.description = payload.description
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="customer_category.updated", entity_type="customer_category", entity_id=category.id)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A category with this name already exists") from None
    return category


@router.delete("/api/v1/customers/categories/{category_id:uuid}", status_code=204)
async def delete_customer_category(category_id: uuid.UUID, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.update")), session: AsyncSession = Depends(get_session)):
    category = await _get_entity(session, CustomerCategory, category_id, tenant.organization_id)
    await session.delete(category)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="customer_category.deleted", entity_type="customer_category", entity_id=category.id)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Category is in use and cannot be deleted") from None
    return Response(status_code=204)


@router.get("/api/v1/suppliers/categories", response_model=list[CategoryResponse])
async def supplier_categories(organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(SupplierCategory).where(SupplierCategory.organization_id == tenant.organization_id).order_by(SupplierCategory.name))).all())


@router.post("/api/v1/suppliers/categories", response_model=CategoryResponse, status_code=201)
async def create_supplier_category(payload: CategoryCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.create")), session: AsyncSession = Depends(get_session)):
    try:
        async with session.begin_nested():
            category = SupplierCategory(organization_id=tenant.organization_id, **payload.model_dump())
            session.add(category)
            await session.flush()
            add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier_category.created", entity_type="supplier_category", entity_id=category.id)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A category with this name already exists") from None
    return category


@router.put("/api/v1/suppliers/categories/{category_id:uuid}", response_model=CategoryResponse)
async def update_supplier_category(category_id: uuid.UUID, payload: CategoryCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.update")), session: AsyncSession = Depends(get_session)):
    category = await _get_entity(session, SupplierCategory, category_id, tenant.organization_id)
    category.name = payload.name
    category.description = payload.description
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier_category.updated", entity_type="supplier_category", entity_id=category.id)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A category with this name already exists") from None
    return category


@router.delete("/api/v1/suppliers/categories/{category_id:uuid}", status_code=204)
async def delete_supplier_category(category_id: uuid.UUID, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.update")), session: AsyncSession = Depends(get_session)):
    category = await _get_entity(session, SupplierCategory, category_id, tenant.organization_id)
    await session.delete(category)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier_category.deleted", entity_type="supplier_category", entity_id=category.id)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Category is in use and cannot be deleted") from None
    return Response(status_code=204)


@router.get("/api/v1/customers", response_model=EntityPage)
async def list_customers(
    organization_id: uuid.UUID = Query(), search: str | None = Query(default=None, max_length=160),
    category_id: uuid.UUID | None = None, status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = False, sort: str = "created_at", order: str = "desc",
    offset: int = Query(default=0, ge=0), limit: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    tenant: TenantAuthorizationContext = Depends(require_permission("customers.read")), session: AsyncSession = Depends(get_session),
):
    if status_filter and status_filter not in {"active", "inactive"}:
        raise HTTPException(status_code=422, detail="Invalid customer status")
    return await _page(session, _list_query(Customer, tenant.organization_id, search=search, category_id=category_id, status_filter=status_filter, include_archived=include_archived, sort=sort, order=order), Customer, offset, limit)


@router.get("/api/v1/suppliers", response_model=EntityPage)
async def list_suppliers(
    organization_id: uuid.UUID = Query(), search: str | None = Query(default=None, max_length=160),
    category_id: uuid.UUID | None = None, status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = False, sort: str = "created_at", order: str = "desc",
    offset: int = Query(default=0, ge=0), limit: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.read")), session: AsyncSession = Depends(get_session),
):
    if status_filter and status_filter not in {"active", "inactive"}:
        raise HTTPException(status_code=422, detail="Invalid supplier status")
    return await _page(session, _list_query(Supplier, tenant.organization_id, search=search, category_id=category_id, status_filter=status_filter, include_archived=include_archived, sort=sort, order=order), Supplier, offset, limit)


@router.post("/api/v1/customers", response_model=CustomerResponse, status_code=201)
async def create_customer(payload: CustomerCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.create")), session: AsyncSession = Depends(get_session)):
    await _validate_category(session, payload.category_id, tenant.organization_id, CustomerCategory)
    await session.scalar(_org_lock(tenant.organization_id))
    await _check_email(session, Customer, str(payload.email) if payload.email else None, tenant.organization_id)
    customer = Customer(organization_id=tenant.organization_id, code=_code("CUS"), **_payload_values(payload))
    try:
        async with session.begin_nested():
            session.add(customer)
            await session.flush()
            add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="customer.created", entity_type="customer", entity_id=customer.id)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Customer code or email is already in use") from None
    return customer


@router.post("/api/v1/suppliers", response_model=SupplierResponse, status_code=201)
async def create_supplier(payload: SupplierCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.create")), session: AsyncSession = Depends(get_session)):
    await _validate_category(session, payload.category_id, tenant.organization_id, SupplierCategory)
    await session.scalar(_org_lock(tenant.organization_id))
    await _check_email(session, Supplier, str(payload.email) if payload.email else None, tenant.organization_id)
    supplier = Supplier(organization_id=tenant.organization_id, code=_code("SUP"), **_payload_values(payload))
    try:
        async with session.begin_nested():
            session.add(supplier)
            await session.flush()
            add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier.created", entity_type="supplier", entity_id=supplier.id)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Supplier code or email is already in use") from None
    return supplier


async def _get_entity(session: AsyncSession, model: type, entity_id: uuid.UUID, organization_id: uuid.UUID):
    entity = await session.scalar(select(model).where(model.id == entity_id, model.organization_id == organization_id))
    if entity is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return entity


@router.get("/api/v1/customers/{customer_id:uuid}", response_model=CustomerResponse)
async def get_customer(customer_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.read")), session: AsyncSession = Depends(get_session)):
    return await _get_entity(session, Customer, customer_id, tenant.organization_id)


@router.get("/api/v1/suppliers/{supplier_id:uuid}", response_model=SupplierResponse)
async def get_supplier(supplier_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.read")), session: AsyncSession = Depends(get_session)):
    return await _get_entity(session, Supplier, supplier_id, tenant.organization_id)


@router.put("/api/v1/customers/{customer_id:uuid}", response_model=CustomerResponse)
async def update_customer(customer_id: uuid.UUID, payload: CustomerCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.update")), session: AsyncSession = Depends(get_session)):
    entity = await _get_entity(session, Customer, customer_id, tenant.organization_id)
    await _validate_category(session, payload.category_id, tenant.organization_id, CustomerCategory)
    await _check_email(session, Customer, str(payload.email) if payload.email else None, tenant.organization_id, entity.id)
    async with session.begin_nested():
        for key, value in _payload_values(payload).items():
            setattr(entity, key, value)
        add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="customer.updated", entity_type="customer", entity_id=entity.id)
    await session.commit()
    await session.refresh(entity)
    return entity


@router.put("/api/v1/suppliers/{supplier_id:uuid}", response_model=SupplierResponse)
async def update_supplier(supplier_id: uuid.UUID, payload: SupplierCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.update")), session: AsyncSession = Depends(get_session)):
    entity = await _get_entity(session, Supplier, supplier_id, tenant.organization_id)
    await _validate_category(session, payload.category_id, tenant.organization_id, SupplierCategory)
    await _check_email(session, Supplier, str(payload.email) if payload.email else None, tenant.organization_id, entity.id)
    async with session.begin_nested():
        for key, value in _payload_values(payload).items():
            setattr(entity, key, value)
        add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action="supplier.updated", entity_type="supplier", entity_id=entity.id)
    await session.commit()
    await session.refresh(entity)
    return entity


async def _archive(model: type, entity_id: uuid.UUID, organization_id: uuid.UUID, tenant: TenantAuthorizationContext, session: AsyncSession, request: Request, restore: bool = False):
    entity = await _get_entity(session, model, entity_id, tenant.organization_id)
    async with session.begin_nested():
        entity.archived_at = None if restore else datetime.now(UTC)
        add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action=f"{model.__name__.lower()}.{'restored' if restore else 'archived'}", entity_type=model.__name__.lower(), entity_id=entity.id)
    await session.commit()


@router.delete("/api/v1/customers/{customer_id:uuid}", status_code=204)
async def archive_customer(customer_id: uuid.UUID, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.delete")), session: AsyncSession = Depends(get_session)):
    await _archive(Customer, customer_id, organization_id, tenant, session, request)
    return Response(status_code=204)


@router.delete("/api/v1/suppliers/{supplier_id:uuid}", status_code=204)
async def archive_supplier(supplier_id: uuid.UUID, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.delete")), session: AsyncSession = Depends(get_session)):
    await _archive(Supplier, supplier_id, organization_id, tenant, session, request)
    return Response(status_code=204)


@router.post("/api/v1/customers/{customer_id:uuid}/restore", status_code=204)
async def restore_customer(customer_id: uuid.UUID, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.update")), session: AsyncSession = Depends(get_session)):
    await _archive(Customer, customer_id, organization_id, tenant, session, request, True)
    return Response(status_code=204)


@router.post("/api/v1/suppliers/{supplier_id:uuid}/restore", status_code=204)
async def restore_supplier(supplier_id: uuid.UUID, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.update")), session: AsyncSession = Depends(get_session)):
    await _archive(Supplier, supplier_id, organization_id, tenant, session, request, True)
    return Response(status_code=204)


async def _related_list(session, parent_model, child_model, parent_id, org_id):
    await _get_entity(session, parent_model, parent_id, org_id)
    fk_name = "customer_id" if parent_model is Customer else "supplier_id"
    return list((await session.scalars(select(child_model).where(child_model.organization_id == org_id, getattr(child_model, fk_name) == parent_id).order_by(child_model.created_at.desc()))).all())


async def _create_related(session, parent_model, child_model, payload, parent_id, tenant, request, entity_type):
    await _get_entity(session, parent_model, parent_id, tenant.organization_id)
    fk_name = "customer_id" if parent_model is Customer else "supplier_id"
    if isinstance(payload, AddressCreate) and (payload.is_default_billing or payload.is_default_shipping):
        filters = [child_model.organization_id == tenant.organization_id, getattr(child_model, fk_name) == parent_id]
        async with session.begin_nested():
            await session.execute(update(child_model).where(*filters).values(**({"is_default_billing": False} if payload.is_default_billing else {}), **({"is_default_shipping": False} if payload.is_default_shipping else {})))
            values = payload.model_dump()
            values.update({"organization_id": tenant.organization_id, fk_name: parent_id})
            if isinstance(payload, NoteCreate):
                values["user_id"] = tenant.auth.user.id
            item = child_model(**values)
            session.add(item)
            await session.flush()
            add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action=f"{entity_type}.address_added", entity_type=entity_type, entity_id=parent_id)
        await session.commit()
        return item
    async with session.begin_nested():
        values = payload.model_dump()
        values.update({"organization_id": tenant.organization_id, fk_name: parent_id})
        if isinstance(payload, NoteCreate):
            values["user_id"] = tenant.auth.user.id
        if isinstance(payload, ContactCreate) and payload.is_primary:
            await session.execute(update(child_model).where(child_model.organization_id == tenant.organization_id, getattr(child_model, fk_name) == parent_id).values(is_primary=False))
        item = child_model(**values)
        session.add(item)
        await session.flush()
        action = "note_added" if isinstance(payload, NoteCreate) else "contact_added"
        add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action=f"{entity_type}.{action}", entity_type=entity_type, entity_id=parent_id)
    await session.commit()
    return item


def _related_routes(prefix: str, parent_model: type, address_model: type, contact_model: type, note_model: type, permission: str) -> None:
    single = "customer_id" if prefix == "customers" else "supplier_id"
    entity = "customer" if prefix == "customers" else "supplier"

    async def list_addresses(parent_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission(f"{permission}.read")), session: AsyncSession = Depends(get_session)):
        return await _related_list(session, parent_model, address_model, parent_id, tenant.organization_id)

    async def create_address(parent_id: uuid.UUID, payload: AddressCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission(f"{permission}.update")), session: AsyncSession = Depends(get_session)):
        return await _create_related(session, parent_model, address_model, payload, parent_id, tenant, request, entity)

    async def list_contacts(parent_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission(f"{permission}.read")), session: AsyncSession = Depends(get_session)):
        return await _related_list(session, parent_model, contact_model, parent_id, tenant.organization_id)

    async def create_contact(parent_id: uuid.UUID, payload: ContactCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission(f"{permission}.update")), session: AsyncSession = Depends(get_session)):
        return await _create_related(session, parent_model, contact_model, payload, parent_id, tenant, request, entity)

    async def list_notes(parent_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission(f"{permission}.read")), session: AsyncSession = Depends(get_session)):
        return await _related_list(session, parent_model, note_model, parent_id, tenant.organization_id)

    async def create_note(parent_id: uuid.UUID, payload: NoteCreate, request: Request, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission(f"{permission}.update")), session: AsyncSession = Depends(get_session)):
        return await _create_related(session, parent_model, note_model, payload, parent_id, tenant, request, entity)

    # Register generated endpoints while keeping both modules on identical contracts.
    router.add_api_route(f"/api/v1/{prefix}/{{parent_id}}/addresses", list_addresses, methods=["GET"], response_model=list[AddressResponse])
    router.add_api_route(f"/api/v1/{prefix}/{{parent_id}}/addresses", create_address, methods=["POST"], response_model=AddressResponse, status_code=201)
    router.add_api_route(f"/api/v1/{prefix}/{{parent_id}}/contacts", list_contacts, methods=["GET"], response_model=list[ContactResponse])
    router.add_api_route(f"/api/v1/{prefix}/{{parent_id}}/contacts", create_contact, methods=["POST"], response_model=ContactResponse, status_code=201)
    router.add_api_route(f"/api/v1/{prefix}/{{parent_id}}/notes", list_notes, methods=["GET"], response_model=list[NoteResponse])
    router.add_api_route(f"/api/v1/{prefix}/{{parent_id}}/notes", create_note, methods=["POST"], response_model=NoteResponse, status_code=201)


_related_routes("customers", Customer, CustomerAddress, CustomerContact, CustomerNote, "customers")
_related_routes("suppliers", Supplier, SupplierAddress, SupplierContact, SupplierNote, "suppliers")


@router.get("/api/v1/customers/{customer_id:uuid}/activity", response_model=AuditLogPage)
async def customer_activity(customer_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.read")), session: AsyncSession = Depends(get_session)):
    await _get_entity(session, Customer, customer_id, tenant.organization_id)
    return await _entity_activity(session, tenant.organization_id, "customer", customer_id)


@router.get("/api/v1/suppliers/{supplier_id:uuid}/activity", response_model=AuditLogPage)
async def supplier_activity(supplier_id: uuid.UUID, organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.read")), session: AsyncSession = Depends(get_session)):
    await _get_entity(session, Supplier, supplier_id, tenant.organization_id)
    return await _entity_activity(session, tenant.organization_id, "supplier", supplier_id)


async def _export(model: type, organization_id: uuid.UUID, session: AsyncSession, file_format: str):
    records = list((await session.scalars(select(model).where(model.organization_id == organization_id, model.archived_at.is_(None)).order_by(model.code))).all())
    headers = [column.name for column in model.__table__.columns if column.name not in {"organization_id", "archived_at"}]
    rows = [[str(getattr(record, key) or "") for key in headers] for record in records]
    if file_format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Records"
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        output = io.BytesIO()
        workbook.save(output)
        return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename={model.__tablename__}.xlsx"})
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename={model.__tablename__}.csv"})


@router.get("/api/v1/customers/export")
async def export_customers(format: str = "csv", organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.export")), session: AsyncSession = Depends(get_session)):
    if format not in {"csv", "xlsx"}:
        raise HTTPException(status_code=422, detail="Format must be csv or xlsx")
    return await _export(Customer, tenant.organization_id, session, format)


@router.get("/api/v1/suppliers/export")
async def export_suppliers(format: str = "csv", organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.export")), session: AsyncSession = Depends(get_session)):
    if format not in {"csv", "xlsx"}:
        raise HTTPException(status_code=422, detail="Format must be csv or xlsx")
    return await _export(Supplier, tenant.organization_id, session, format)


async def _import_csv(file: UploadFile, model: type, payload_type: type, prefix: str, tenant: TenantAuthorizationContext, session: AsyncSession, request: Request) -> ImportResult:
    content = await file.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="CSV file exceeds 2 MB")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        if not reader.fieldnames:
            raise ValueError("CSV must include a header row")
        valid = []
        errors = []
        seen_emails: set[str] = set()
        await session.scalar(_org_lock(tenant.organization_id))
        for line, row in enumerate(reader, start=2):
            try:
                clean_row = {key: (value.strip() or None) if isinstance(value, str) else value for key, value in row.items()}
                payload = payload_type.model_validate(clean_row)
                await _validate_category(session, payload.category_id, tenant.organization_id, CustomerCategory if model is Customer else SupplierCategory)
                email = str(payload.email).casefold() if payload.email else None
                if email and email in seen_emails:
                    raise ValueError("Duplicate email in this CSV")
                await _check_email(session, model, email, tenant.organization_id)
                if email:
                    seen_emails.add(email)
                valid.append(payload)
            except (ValueError, TypeError, HTTPException) as exc:
                detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
                errors.append(f"Row {line}: {detail}")
        async with session.begin_nested():
            for payload in valid:
                values = _payload_values(payload)
                values["organization_id"] = tenant.organization_id
                values["code"] = _code(prefix)
                record = model(**values)
                session.add(record)
                await session.flush()
                add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id, action=f"{model.__name__.lower()}.created", entity_type=model.__name__.lower(), entity_id=record.id, metadata={"source": "csv_import"})
            await session.flush()
        await session.commit()
        return ImportResult(imported=len(valid), rejected=len(errors), errors=errors[:100])
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid CSV: {exc}") from None
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="One or more CRM records conflict with existing organization data") from None


@router.post("/api/v1/customers/import", response_model=ImportResult)
async def import_customers(request: Request, file: UploadFile = File(), organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("customers.import")), session: AsyncSession = Depends(get_session)):
    return await _import_csv(file, Customer, CustomerCreate, "CUS", tenant, session, request)


@router.post("/api/v1/suppliers/import", response_model=ImportResult)
async def import_suppliers(request: Request, file: UploadFile = File(), organization_id: uuid.UUID = Query(), tenant: TenantAuthorizationContext = Depends(require_permission("suppliers.import")), session: AsyncSession = Depends(get_session)):
    return await _import_csv(file, Supplier, SupplierCreate, "SUP", tenant, session, request)
