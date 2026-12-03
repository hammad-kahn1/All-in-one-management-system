"""Organization-isolated product catalog, warehouse and inventory APIs."""

import csv
import io
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from openpyxl import Workbook

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import (
    Organization, Product, ProductBrand, ProductCategory, ProductImage, ProductVariant, ReorderRule,
    StockAdjustment, StockAdjustmentItem, StockBalance, StockMovement, StockReservation,
    StockTransfer, StockTransferItem, UnitOfMeasure, Warehouse, WarehouseLocation,
    Membership,
)
from app.schemas.inventory import (
    AdjustmentInput, BrandInput, CategoryInput, LocationInput, ProductInput, ReorderRuleInput,
    ProductResponse, ReservationInput, StockOperation, TransferInput, TransferReceipt,
    UnitInput, VariantInput, WarehouseInput,
)
from app.services.inventory import post_movement

router = APIRouter(tags=["products, inventory and warehouses"])
PAGE_MAX = 100
MAX_IMPORT_BYTES = 2_000_000


def _require_org_scope(permission: str):
    """Inventory APIs currently require organization-wide role scope."""
    base_dependency = require_permission(permission)

    async def dependency(tenant: TenantAuthorizationContext = Depends(base_dependency)):
        if tenant.branch_id is not None:
            raise HTTPException(403, "Inventory access requires an organization-wide permission")
        return tenant

    return dependency


def _code(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "A conflicting product or inventory record already exists") from exc


async def _get_product(session, organization_id: UUID, product_id: UUID) -> Product:
    item = await session.scalar(select(Product).where(
        Product.id == product_id, Product.organization_id == organization_id,
    ))
    if item is None:
        raise HTTPException(404, "Product not found")
    return item


async def _ensure_barcode_available(session: AsyncSession, organization_id: UUID, barcode: str | None, *, product_id: UUID | None = None, variant_id: UUID | None = None) -> None:
    if not barcode:
        return
    product_query = select(Product.id).where(Product.organization_id == organization_id, Product.barcode == barcode)
    if product_id: product_query = product_query.where(Product.id != product_id)
    variant_query = select(ProductVariant.id).where(ProductVariant.organization_id == organization_id, ProductVariant.barcode == barcode)
    if variant_id: variant_query = variant_query.where(ProductVariant.id != variant_id)
    if await session.scalar(product_query.limit(1)) or await session.scalar(variant_query.limit(1)):
        raise HTTPException(409, "Barcode is already in use in this organization")


async def _validate_manager(session: AsyncSession, organization_id: UUID, manager_id: UUID | None) -> None:
    if manager_id is None:
        return
    member = await session.scalar(select(Membership.id).where(Membership.organization_id == organization_id, Membership.user_id == manager_id, Membership.status == "active"))
    if member is None:
        raise HTTPException(422, "Warehouse manager must be an active organization member")


@router.get("/api/v1/product-categories")
async def list_categories(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(ProductCategory).where(ProductCategory.organization_id == tenant.organization_id).order_by(ProductCategory.name))).all())


@router.post("/api/v1/product-categories", status_code=201)
async def create_category(payload: CategoryInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("categories.manage")), session: AsyncSession = Depends(get_session)):
    values = payload.model_dump()
    if values["parent_id"] and await session.scalar(select(ProductCategory.id).where(ProductCategory.id == values["parent_id"], ProductCategory.organization_id == tenant.organization_id)) is None:
        raise HTTPException(422, "Parent category does not belong to this organization")
    record = ProductCategory(organization_id=tenant.organization_id, **values)
    session.add(record); await session.flush(); await _commit(session)
    return record


@router.delete("/api/v1/product-categories/{category_id}", status_code=204)
async def delete_category(category_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("categories.manage")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(ProductCategory).where(ProductCategory.id == category_id, ProductCategory.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Category not found")
    record.status = "inactive"
    await _commit(session)


@router.put("/api/v1/product-categories/{category_id}")
async def update_category(category_id: UUID, payload: CategoryInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("categories.manage")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(ProductCategory).where(ProductCategory.id == category_id, ProductCategory.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Category not found")
    for key, value in payload.model_dump().items(): setattr(record, key, value)
    await _commit(session); return record


@router.get("/api/v1/product-brands")
async def list_brands(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(ProductBrand).where(ProductBrand.organization_id == tenant.organization_id).order_by(ProductBrand.name))).all())


@router.post("/api/v1/product-brands", status_code=201)
async def create_brand(payload: BrandInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("brands.manage")), session: AsyncSession = Depends(get_session)):
    values = payload.model_dump(); values["logo_url"] = str(values["logo_url"]) if values["logo_url"] else None
    record = ProductBrand(organization_id=tenant.organization_id, **values)
    session.add(record); await session.flush(); await _commit(session); return record


@router.put("/api/v1/product-brands/{brand_id}")
async def update_brand(brand_id: UUID, payload: BrandInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("brands.manage")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(ProductBrand).where(ProductBrand.id == brand_id, ProductBrand.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Brand not found")
    values = payload.model_dump(); values["logo_url"] = str(values["logo_url"]) if values["logo_url"] else None
    for key, value in values.items(): setattr(record, key, value)
    await _commit(session); return record


@router.delete("/api/v1/product-brands/{brand_id}", status_code=204)
async def delete_brand(brand_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("brands.manage")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(ProductBrand).where(ProductBrand.id == brand_id, ProductBrand.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Brand not found")
    record.status = "inactive"; await _commit(session)


@router.get("/api/v1/units-of-measure")
async def list_units(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(UnitOfMeasure).where(UnitOfMeasure.organization_id == tenant.organization_id).order_by(UnitOfMeasure.name))).all())


@router.post("/api/v1/units-of-measure", status_code=201)
async def create_unit(payload: UnitInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("settings.manage")), session: AsyncSession = Depends(get_session)):
    record = UnitOfMeasure(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(record); await session.flush(); await _commit(session); return record


@router.get("/api/v1/products")
async def list_products(organization_id: UUID = Query(), search: str | None = None, category_id: UUID | None = None, brand_id: UUID | None = None, status_filter: str | None = Query(None, alias="status"), include_archived: bool = False, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=PAGE_MAX), sort: str = "name", order: str = "asc", tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    allowed = {"name", "sku", "barcode", "created_at", "updated_at", "selling_price", "purchase_price"}
    if sort not in allowed or order not in {"asc", "desc"}: raise HTTPException(422, "Unsupported sort or order")
    query = select(Product).where(Product.organization_id == tenant.organization_id)
    if not include_archived: query = query.where(Product.archived_at.is_(None))
    if status_filter: query = query.where(Product.status == status_filter)
    if category_id: query = query.where(Product.category_id == category_id)
    if brand_id: query = query.where(Product.brand_id == brand_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern), Product.barcode.ilike(pattern)))
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    column = getattr(Product, sort); query = query.order_by(column.desc() if order == "desc" else column.asc(), Product.id)
    return {"items": list((await session.scalars(query.offset(offset).limit(limit))).all()), "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/products", response_model=ProductResponse, status_code=201)
async def create_product(payload: ProductInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.create")), session: AsyncSession = Depends(get_session)):
    await _ensure_barcode_available(session, tenant.organization_id, payload.barcode)
    values = payload.model_dump(); values["sku"] = values["sku"] or _code("SKU")
    record = Product(organization_id=tenant.organization_id, **values)
    session.add(record); await session.flush(); await _commit(session); return record


@router.get("/api/v1/products/barcode/{barcode}")
async def barcode_lookup(barcode: str, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    product = await session.scalar(select(Product).where(Product.organization_id == tenant.organization_id, Product.barcode == barcode, Product.archived_at.is_(None)))
    if product: return {"kind": "product", "item": product}
    variant = await session.scalar(select(ProductVariant).where(ProductVariant.organization_id == tenant.organization_id, ProductVariant.barcode == barcode, ProductVariant.archived_at.is_(None)))
    if variant: return {"kind": "variant", "item": variant}
    raise HTTPException(404, "No product matches this barcode")


@router.get("/api/v1/products/export")
async def export_products(format: str = Query("csv", pattern="^(csv|xlsx)$"), organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.export")), session: AsyncSession = Depends(get_session)):
    products = list((await session.scalars(select(Product).where(Product.organization_id == tenant.organization_id).order_by(Product.name).limit(50_000))).all())
    headers = ["sku", "barcode", "name", "description", "product_type", "category_id", "brand_id", "purchase_price", "selling_price", "tax_rate", "minimum_stock", "reorder_level", "reorder_quantity", "status"]
    def export_value(value):
        text_value = "" if value is None else str(value)
        return f"'{text_value}" if text_value.startswith(("=", "+", "-", "@")) else text_value
    rows = [[export_value(getattr(p, field)) for field in headers] for p in products]
    if format == "xlsx":
        workbook = Workbook(); sheet = workbook.active; sheet.title = "Products"; sheet.append(headers)
        for row in rows: sheet.append(row)
        output = io.BytesIO(); workbook.save(output)
        return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=products.xlsx"})
    output = io.StringIO(); writer = csv.writer(output); writer.writerow(headers); writer.writerows(rows)
    return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=products.csv"})


@router.post("/api/v1/products/import")
async def import_products(file: UploadFile = File(), organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.import")), session: AsyncSession = Depends(get_session)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(415, "Upload a CSV file")
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    await file.close()
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "Import file is larger than the 2 MB limit")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        required = {"name", "unit_code"}
        if not reader.fieldnames or not required.issubset({field.strip().lower() for field in reader.fieldnames}):
            raise HTTPException(422, "CSV requires name and unit_code columns")
        imported, rejected, errors = 0, 0, []
        for row_number, row in enumerate(reader, start=2):
            if row_number > 5001:
                rejected += 1; errors.append("Import stopped at the 5,000 row limit"); break
            values = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
            try:
                async with session.begin_nested():
                    unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.organization_id == tenant.organization_id, UnitOfMeasure.code == values["unit_code"].upper(), UnitOfMeasure.status == "active"))
                    if unit is None: raise ValueError("Unknown organization unit_code")
                    await _ensure_barcode_available(session, tenant.organization_id, values.get("barcode") or None)
                    product = Product(organization_id=tenant.organization_id, sku=values.get("sku") or _code("SKU"), barcode=values.get("barcode") or None, name=values["name"], description=values.get("description") or None, unit_id=unit.id, purchase_price=Decimal(values.get("purchase_price") or "0"), selling_price=Decimal(values.get("selling_price") or "0"), minimum_stock=Decimal(values.get("minimum_stock") or "0"), reorder_level=Decimal(values.get("reorder_level") or "0"), reorder_quantity=Decimal(values.get("reorder_quantity") or "0"))
                    session.add(product); await session.flush(); imported += 1
            except (ValueError, ArithmeticError, IntegrityError) as exc:
                rejected += 1
                errors.append(f"Row {row_number}: {str(exc)[:180]}")
                if len(errors) >= 100: break
        await session.commit()
        return {"imported": imported, "rejected": rejected, "errors": errors}
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must use UTF-8 text") from None


@router.get("/api/v1/products/{product_id}")
async def get_product(product_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    product = await _get_product(session, tenant.organization_id, product_id)
    variants = list((await session.scalars(select(ProductVariant).where(ProductVariant.organization_id == tenant.organization_id, ProductVariant.product_id == product_id).order_by(ProductVariant.created_at))).all())
    images = list((await session.scalars(select(ProductImage).where(ProductImage.organization_id == tenant.organization_id, ProductImage.product_id == product_id).order_by(ProductImage.sort_order))).all())
    balances = list((await session.scalars(select(StockBalance).where(StockBalance.organization_id == tenant.organization_id, StockBalance.product_id == product_id))).all())
    return {"product": product, "variants": variants, "images": images, "stock": balances}


@router.put("/api/v1/products/{product_id}", response_model=ProductResponse)
async def update_product(product_id: UUID, payload: ProductInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.update")), session: AsyncSession = Depends(get_session)):
    record = await _get_product(session, tenant.organization_id, product_id)
    await _ensure_barcode_available(session, tenant.organization_id, payload.barcode, product_id=product_id)
    for key, value in payload.model_dump(exclude={"sku"}).items(): setattr(record, key, value)
    await _commit(session); return record


@router.delete("/api/v1/products/{product_id}", status_code=204)
async def archive_product(product_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.delete")), session: AsyncSession = Depends(get_session)):
    record = await _get_product(session, tenant.organization_id, product_id)
    record.archived_at = datetime.now(UTC); record.status = "inactive"; await _commit(session)


@router.post("/api/v1/products/{product_id}/restore", response_model=ProductResponse)
async def restore_product(product_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.update")), session: AsyncSession = Depends(get_session)):
    record = await _get_product(session, tenant.organization_id, product_id)
    record.archived_at = None; record.status = "active"; await _commit(session); return record


@router.get("/api/v1/products/{product_id}/variants")
async def list_variants(product_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.read")), session: AsyncSession = Depends(get_session)):
    await _get_product(session, tenant.organization_id, product_id)
    return list((await session.scalars(select(ProductVariant).where(ProductVariant.product_id == product_id, ProductVariant.organization_id == tenant.organization_id, ProductVariant.archived_at.is_(None)).order_by(ProductVariant.name))).all())


@router.post("/api/v1/products/{product_id}/variants", status_code=201)
async def create_variant(product_id: UUID, payload: VariantInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.update")), session: AsyncSession = Depends(get_session)):
    product = await _get_product(session, tenant.organization_id, product_id)
    if product.product_type != "variant_parent": raise HTTPException(422, "Only variant-parent products may have variants")
    await _ensure_barcode_available(session, tenant.organization_id, payload.barcode)
    values = payload.model_dump(); values["sku"] = values["sku"] or _code("SKU")
    item = ProductVariant(organization_id=tenant.organization_id, product_id=product_id, **values)
    session.add(item); await session.flush(); await _commit(session); return item


@router.put("/api/v1/products/{product_id}/variants/{variant_id}")
async def update_variant(product_id: UUID, variant_id: UUID, payload: VariantInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.update")), session: AsyncSession = Depends(get_session)):
    item = await session.scalar(select(ProductVariant).where(ProductVariant.id == variant_id, ProductVariant.product_id == product_id, ProductVariant.organization_id == tenant.organization_id))
    if item is None: raise HTTPException(404, "Product variant not found")
    await _ensure_barcode_available(session, tenant.organization_id, payload.barcode, variant_id=variant_id)
    values = payload.model_dump(exclude={"sku"})
    for key, value in values.items(): setattr(item, key, value)
    await _commit(session); return item


@router.delete("/api/v1/products/{product_id}/variants/{variant_id}", status_code=204)
async def archive_variant(product_id: UUID, variant_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.update")), session: AsyncSession = Depends(get_session)):
    item = await session.scalar(select(ProductVariant).where(ProductVariant.id == variant_id, ProductVariant.product_id == product_id, ProductVariant.organization_id == tenant.organization_id))
    if item is None: raise HTTPException(404, "Product variant not found")
    item.archived_at = datetime.now(UTC); item.status = "inactive"; await _commit(session)


@router.post("/api/v1/products/{product_id}/images", status_code=201)
async def add_product_image(product_id: UUID, image_url: str, alt_text: str | None = None, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("products.update")), session: AsyncSession = Depends(get_session)):
    await _get_product(session, tenant.organization_id, product_id)
    image = ProductImage(organization_id=tenant.organization_id, product_id=product_id, image_url=image_url, alt_text=alt_text)
    session.add(image); await session.flush(); await _commit(session); return image


@router.get("/api/v1/warehouses")
async def list_warehouses(organization_id: UUID = Query(), include_archived: bool = False, tenant: TenantAuthorizationContext = Depends(_require_org_scope("warehouses.read")), session: AsyncSession = Depends(get_session)):
    query = select(Warehouse).where(Warehouse.organization_id == tenant.organization_id)
    if not include_archived: query = query.where(Warehouse.archived_at.is_(None))
    return list((await session.scalars(query.order_by(Warehouse.name))).all())


@router.post("/api/v1/warehouses", status_code=201)
async def create_warehouse(payload: WarehouseInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("warehouses.create")), session: AsyncSession = Depends(get_session)):
    await _validate_manager(session, tenant.organization_id, payload.manager_user_id)
    record = Warehouse(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(record); await session.flush(); await _commit(session); return record


@router.get("/api/v1/warehouses/{warehouse_id}")
async def get_warehouse(warehouse_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("warehouses.read")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Warehouse not found")
    locations = list((await session.scalars(select(WarehouseLocation).where(WarehouseLocation.warehouse_id == warehouse_id, WarehouseLocation.organization_id == tenant.organization_id).order_by(WarehouseLocation.code))).all())
    return {"warehouse": record, "locations": locations}


@router.put("/api/v1/warehouses/{warehouse_id}")
async def update_warehouse(warehouse_id: UUID, payload: WarehouseInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("warehouses.update")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Warehouse not found")
    await _validate_manager(session, tenant.organization_id, payload.manager_user_id)
    for key, value in payload.model_dump().items(): setattr(record, key, value)
    await _commit(session); return record


@router.post("/api/v1/warehouses/{warehouse_id}/locations", status_code=201)
async def create_location(warehouse_id: UUID, payload: LocationInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("warehouses.update")), session: AsyncSession = Depends(get_session)):
    warehouse = await session.scalar(select(Warehouse.id).where(Warehouse.id == warehouse_id, Warehouse.organization_id == tenant.organization_id))
    if warehouse is None: raise HTTPException(404, "Warehouse not found")
    item = WarehouseLocation(organization_id=tenant.organization_id, warehouse_id=warehouse_id, **payload.model_dump())
    session.add(item); await session.flush(); await _commit(session); return item


@router.delete("/api/v1/warehouses/{warehouse_id}", status_code=204)
async def archive_warehouse(warehouse_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("warehouses.delete")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Warehouse not found")
    record.is_active = False; record.archived_at = datetime.now(UTC); await _commit(session)


async def _post_operation(body: StockOperation, tenant, session, user_id, *, receiving: bool):
    rows = []
    for index, line in enumerate(body.lines):
        if not receiving:
            balance = await session.scalar(select(StockBalance).where(
                StockBalance.organization_id == tenant.organization_id,
                StockBalance.warehouse_id == line.warehouse_id, StockBalance.product_id == line.product_id,
                StockBalance.variant_id == line.variant_id, StockBalance.location_id == line.location_id,
            ).with_for_update())
            if balance is None: raise HTTPException(409, "Insufficient stock")
            cost = balance.average_cost
        else:
            if line.unit_cost is None:
                raise HTTPException(422, "A unit cost is required for stock receipts")
            cost = line.unit_cost
        row = await post_movement(
            session, organization_id=tenant.organization_id, warehouse_id=line.warehouse_id,
            product_id=line.product_id, variant_id=line.variant_id, location_id=line.location_id,
            unit_id=line.unit_id, quantity=line.quantity,
            movement_type="stock_receipt" if receiving else "stock_issue",
            idempotency_key=f"{body.idempotency_key}:{index}", user_id=user_id,
            stock_sign=1 if receiving else -1, unit_cost=cost,
            reference_type=body.reference_type, reference_id=body.reference_id, notes=line.notes,
        )
        rows.append(row)
    await _commit(session)
    return rows


@router.post("/api/v1/inventory/receipts", status_code=201)
async def receive_stock(body: StockOperation, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.receive")), session: AsyncSession = Depends(get_session)):
    return await _post_operation(body, tenant, session, tenant.auth.user.id, receiving=True)


@router.post("/api/v1/inventory/opening-stock", status_code=201)
async def post_opening_stock(body: StockOperation, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.receive")), session: AsyncSession = Depends(get_session)):
    rows = []
    for index, line in enumerate(body.lines):
        if line.unit_cost is None: raise HTTPException(422, "Opening stock requires a unit cost")
        rows.append(await post_movement(session, organization_id=tenant.organization_id, warehouse_id=line.warehouse_id, product_id=line.product_id, variant_id=line.variant_id, location_id=line.location_id, unit_id=line.unit_id, quantity=line.quantity, movement_type="opening_stock", idempotency_key=f"{body.idempotency_key}:{index}", user_id=tenant.auth.user.id, unit_cost=line.unit_cost, reference_type=body.reference_type or "opening_stock", reference_id=body.reference_id, notes=line.notes))
    await _commit(session); return rows


@router.post("/api/v1/inventory/issues", status_code=201)
async def issue_stock(body: StockOperation, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.issue")), session: AsyncSession = Depends(get_session)):
    return await _post_operation(body, tenant, session, tenant.auth.user.id, receiving=False)


@router.get("/api/v1/inventory/balances")
@router.get("/api/v1/inventory")
async def inventory_balances(organization_id: UUID = Query(), warehouse_id: UUID | None = None, product_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=PAGE_MAX), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.read")), session: AsyncSession = Depends(get_session)):
    query = select(StockBalance).where(StockBalance.organization_id == tenant.organization_id)
    if warehouse_id: query = query.where(StockBalance.warehouse_id == warehouse_id)
    if product_id: query = query.where(StockBalance.product_id == product_id)
    rows = list((await session.scalars(query.order_by(StockBalance.updated_at.desc()).offset(offset).limit(limit))).all())
    return [{"id": r.id, "warehouse_id": r.warehouse_id, "product_id": r.product_id, "variant_id": r.variant_id, "location_id": r.location_id, "on_hand": r.on_hand, "reserved": r.reserved, "available": r.on_hand-r.reserved, "average_cost": r.average_cost, "valuation": r.on_hand*r.average_cost} for r in rows]


@router.get("/api/v1/inventory/movements")
async def inventory_movements(organization_id: UUID = Query(), warehouse_id: UUID | None = None, product_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=PAGE_MAX), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.read")), session: AsyncSession = Depends(get_session)):
    query = select(StockMovement).where(StockMovement.organization_id == tenant.organization_id)
    if warehouse_id: query = query.where(StockMovement.warehouse_id == warehouse_id)
    if product_id: query = query.where(StockMovement.product_id == product_id)
    return list((await session.scalars(query.order_by(StockMovement.created_at.desc()).offset(offset).limit(limit))).all())


@router.post("/api/v1/inventory/adjustments", status_code=201)
async def create_adjustment(body: AdjustmentInput, request: Request, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.adjust")), session: AsyncSession = Depends(get_session)):
    adjustment = StockAdjustment(organization_id=tenant.organization_id, warehouse_id=body.warehouse_id, reason=body.reason, idempotency_key=body.idempotency_key, created_by=tenant.auth.user.id)
    session.add(adjustment); await session.flush()
    for line in body.lines:
        balance = await session.scalar(select(StockBalance).where(StockBalance.organization_id == tenant.organization_id, StockBalance.warehouse_id == body.warehouse_id, StockBalance.product_id == line.product_id, StockBalance.variant_id == line.variant_id, StockBalance.location_id == line.location_id).with_for_update())
        unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == line.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        product = await _get_product(session, tenant.organization_id, line.product_id)
        product_unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        if unit is None or product_unit is None or unit.dimension != product_unit.dimension: raise HTTPException(422, "Incompatible adjustment unit")
        system_in_entered_unit = (balance.on_hand if balance else Decimal("0")) * product_unit.factor_to_base / unit.factor_to_base
        item = StockAdjustmentItem(organization_id=tenant.organization_id, adjustment_id=adjustment.id, product_id=line.product_id, variant_id=line.variant_id, location_id=line.location_id, unit_id=line.unit_id, system_quantity=system_in_entered_unit, counted_quantity=line.counted_quantity)
        session.add(item)
    await session.flush(); await _commit(session)
    return {"adjustment": adjustment, "items": list((await session.scalars(select(StockAdjustmentItem).where(StockAdjustmentItem.adjustment_id == adjustment.id))).all())}


@router.post("/api/v1/inventory/adjustments/{adjustment_id}/approve")
async def approve_adjustment(adjustment_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.approve_adjustments")), session: AsyncSession = Depends(get_session)):
    await session.scalar(select(Organization.id).where(Organization.id == tenant.organization_id).with_for_update())
    adjustment = await session.scalar(select(StockAdjustment).where(StockAdjustment.id == adjustment_id, StockAdjustment.organization_id == tenant.organization_id).with_for_update())
    if adjustment is None: raise HTTPException(404, "Adjustment not found")
    if adjustment.status != "pending": raise HTTPException(409, "Adjustment is not pending")
    items = list((await session.scalars(select(StockAdjustmentItem).where(StockAdjustmentItem.adjustment_id == adjustment_id, StockAdjustmentItem.organization_id == tenant.organization_id))).all())
    for i, item in enumerate(items):
        balance = await session.scalar(select(StockBalance).where(StockBalance.organization_id == tenant.organization_id, StockBalance.warehouse_id == adjustment.warehouse_id, StockBalance.product_id == item.product_id, StockBalance.variant_id == item.variant_id, StockBalance.location_id == item.location_id).with_for_update())
        unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == item.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        product = await _get_product(session, tenant.organization_id, item.product_id)
        product_unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        if unit is None or product_unit is None: raise HTTPException(422, "Adjustment unit is unavailable")
        current_entered = (balance.on_hand if balance else Decimal("0")) * product_unit.factor_to_base / unit.factor_to_base
        variance = item.counted_quantity - current_entered
        if variance == 0: continue
        await post_movement(session, organization_id=tenant.organization_id, warehouse_id=adjustment.warehouse_id, product_id=item.product_id, variant_id=item.variant_id, location_id=item.location_id, unit_id=item.unit_id, quantity=abs(variance), movement_type="stock_adjustment_increase" if variance > 0 else "stock_adjustment_decrease", idempotency_key=f"adjustment:{adjustment.id}:{i}", user_id=tenant.auth.user.id, stock_sign=1 if variance > 0 else -1, reference_type="adjustment", reference_id=adjustment.id)
    adjustment.status = "posted"; adjustment.approved_by = tenant.auth.user.id; adjustment.approved_at = datetime.now(UTC)
    await _commit(session); return adjustment


@router.get("/api/v1/inventory/adjustments")
async def list_adjustments(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(StockAdjustment).where(StockAdjustment.organization_id == tenant.organization_id).order_by(StockAdjustment.created_at.desc()))).all())


@router.post("/api/v1/inventory/adjustments/{adjustment_id}/reject")
async def reject_adjustment(adjustment_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.approve_adjustments")), session: AsyncSession = Depends(get_session)):
    adjustment = await session.scalar(select(StockAdjustment).where(StockAdjustment.id == adjustment_id, StockAdjustment.organization_id == tenant.organization_id).with_for_update())
    if adjustment is None: raise HTTPException(404, "Adjustment not found")
    if adjustment.status != "pending": raise HTTPException(409, "Only pending adjustments may be rejected")
    adjustment.status = "rejected"; adjustment.approved_by = tenant.auth.user.id; adjustment.approved_at = datetime.now(UTC)
    await _commit(session); return adjustment


@router.post("/api/v1/inventory/reservations", status_code=201)
async def reserve_stock(body: ReservationInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.manage")), session: AsyncSession = Depends(get_session)):
    existing = await session.scalar(select(StockReservation).where(StockReservation.organization_id == tenant.organization_id, StockReservation.idempotency_key == body.idempotency_key))
    if existing: return existing
    movement = await post_movement(session, organization_id=tenant.organization_id, warehouse_id=body.warehouse_id, product_id=body.product_id, variant_id=body.variant_id, location_id=body.location_id, unit_id=body.unit_id, quantity=body.quantity, movement_type="reservation", idempotency_key=body.idempotency_key, user_id=tenant.auth.user.id, reserved_sign=1, reference_type=body.reference_type, reference_id=body.reference_id)
    row = StockReservation(organization_id=tenant.organization_id, warehouse_id=body.warehouse_id, product_id=body.product_id, variant_id=body.variant_id, location_id=body.location_id, unit_id=body.unit_id, quantity=body.quantity, base_quantity=movement.base_quantity, idempotency_key=body.idempotency_key, reference_type=body.reference_type, reference_id=body.reference_id)
    session.add(row); await session.flush(); await _commit(session); return row


@router.post("/api/v1/inventory/reservations/{reservation_id}/release")
async def release_reservation(reservation_id: UUID, idempotency_key: str = Query(min_length=8, max_length=100), organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.manage")), session: AsyncSession = Depends(get_session)):
    row = await session.scalar(select(StockReservation).where(StockReservation.id == reservation_id, StockReservation.organization_id == tenant.organization_id).with_for_update())
    if row is None: raise HTTPException(404, "Reservation not found")
    amount = row.quantity - row.released_quantity
    if amount <= 0: return row
    await post_movement(session, organization_id=tenant.organization_id, warehouse_id=row.warehouse_id, product_id=row.product_id, variant_id=row.variant_id, location_id=row.location_id, unit_id=row.unit_id, quantity=amount, movement_type="reservation_release", idempotency_key=idempotency_key, user_id=tenant.auth.user.id, reserved_sign=-1, reference_type="reservation", reference_id=row.id)
    row.released_quantity = row.quantity; row.status = "released"; await _commit(session); return row


@router.get("/api/v1/inventory/reorder-report")
async def reorder_report(organization_id: UUID = Query(), warehouse_id: UUID | None = None, tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.reports.read")), session: AsyncSession = Depends(get_session)):
    query = select(StockBalance).where(StockBalance.organization_id == tenant.organization_id)
    if warehouse_id: query = query.where(StockBalance.warehouse_id == warehouse_id)
    rows = list((await session.scalars(query)).all())
    output = []
    for row in rows:
        product = await _get_product(session, tenant.organization_id, row.product_id)
        rule = await session.scalar(select(ReorderRule).where(ReorderRule.organization_id == tenant.organization_id, ReorderRule.warehouse_id == row.warehouse_id, ReorderRule.product_id == row.product_id, ReorderRule.variant_id == row.variant_id))
        threshold = rule.reorder_level if rule else product.reorder_level
        reorder_qty = rule.reorder_quantity if rule else product.reorder_quantity
        if row.on_hand-row.reserved <= threshold:
            output.append({"balance": row, "sku": product.sku, "product_name": product.name, "reorder_level": threshold, "reorder_quantity": reorder_qty, "status": "out_of_stock" if row.on_hand == 0 else "low_stock"})
    return output


@router.get("/api/v1/inventory/reorder-rules")
async def list_reorder_rules(organization_id: UUID = Query(), warehouse_id: UUID | None = None, tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.reports.read")), session: AsyncSession = Depends(get_session)):
    query = select(ReorderRule).where(ReorderRule.organization_id == tenant.organization_id)
    if warehouse_id: query = query.where(ReorderRule.warehouse_id == warehouse_id)
    return list((await session.scalars(query.order_by(ReorderRule.warehouse_id, ReorderRule.product_id))).all())


@router.post("/api/v1/inventory/reorder-rules", status_code=201)
async def save_reorder_rule(payload: ReorderRuleInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.manage")), session: AsyncSession = Depends(get_session)):
    rule = await session.scalar(select(ReorderRule).where(ReorderRule.organization_id == tenant.organization_id, ReorderRule.warehouse_id == payload.warehouse_id, ReorderRule.product_id == payload.product_id, ReorderRule.variant_id == payload.variant_id).with_for_update())
    if rule is None:
        rule = ReorderRule(organization_id=tenant.organization_id, **payload.model_dump())
        session.add(rule)
    else:
        for key, value in payload.model_dump().items(): setattr(rule, key, value)
    await session.flush(); await _commit(session); return rule


@router.get("/api/v1/inventory/valuation")
async def inventory_valuation(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("inventory.reports.read")), session: AsyncSession = Depends(get_session)):
    rows = list((await session.scalars(select(StockBalance).where(StockBalance.organization_id == tenant.organization_id))).all())
    on_hand_value = sum((r.on_hand*r.average_cost for r in rows), Decimal(0))
    transit_rows = (await session.execute(select(StockTransferItem, StockTransfer.status).join(StockTransfer, StockTransfer.id == StockTransferItem.transfer_id).where(StockTransferItem.organization_id == tenant.organization_id, StockTransfer.status.in_(("in_transit", "partially_received"))))).all()
    in_transit_value = sum(((item.base_quantity-item.received_base_quantity)*item.unit_cost for item, _status in transit_rows), Decimal(0))
    return {"method": "perpetual_weighted_average", "on_hand_value": on_hand_value, "in_transit_value": in_transit_value, "value": on_hand_value + in_transit_value, "currency": "organization default currency", "currency_note": "Product prices use organization currency; no currency conversion is applied."}


@router.get("/api/v1/stock-transfers")
async def list_transfers(organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("stock_transfers.read")), session: AsyncSession = Depends(get_session)):
    return list((await session.scalars(select(StockTransfer).where(StockTransfer.organization_id == tenant.organization_id).order_by(StockTransfer.created_at.desc()))).all())


@router.post("/api/v1/stock-transfers", status_code=201)
async def create_transfer(body: TransferInput, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("stock_transfers.create")), session: AsyncSession = Depends(get_session)):
    prior = await session.scalar(select(StockTransfer).where(StockTransfer.organization_id == tenant.organization_id, StockTransfer.idempotency_key == body.idempotency_key))
    if prior: return prior
    record = StockTransfer(organization_id=tenant.organization_id, source_warehouse_id=body.source_warehouse_id, destination_warehouse_id=body.destination_warehouse_id, idempotency_key=body.idempotency_key, notes=body.notes, created_by=tenant.auth.user.id)
    session.add(record); await session.flush()
    for line in body.lines:
        product = await _get_product(session, tenant.organization_id, line.product_id)
        input_unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == line.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        product_unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        if input_unit is None or product_unit is None or input_unit.dimension != product_unit.dimension: raise HTTPException(422, "Incompatible transfer unit")
        base = line.quantity * input_unit.factor_to_base / product_unit.factor_to_base
        session.add(StockTransferItem(organization_id=tenant.organization_id, transfer_id=record.id, product_id=line.product_id, variant_id=line.variant_id, source_location_id=line.source_location_id, destination_location_id=line.destination_location_id, unit_id=line.unit_id, quantity=line.quantity, base_quantity=base, unit_cost=0))
    await session.flush(); await _commit(session); return record


@router.get("/api/v1/stock-transfers/{transfer_id}")
async def get_transfer(transfer_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("stock_transfers.read")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(StockTransfer).where(StockTransfer.id == transfer_id, StockTransfer.organization_id == tenant.organization_id))
    if record is None: raise HTTPException(404, "Transfer not found")
    items = list((await session.scalars(select(StockTransferItem).where(StockTransferItem.transfer_id == transfer_id, StockTransferItem.organization_id == tenant.organization_id))).all())
    return {"transfer": record, "items": items}


@router.post("/api/v1/stock-transfers/{transfer_id}/approve")
async def approve_transfer(transfer_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("stock_transfers.approve")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(StockTransfer).where(StockTransfer.id == transfer_id, StockTransfer.organization_id == tenant.organization_id).with_for_update())
    if record is None: raise HTTPException(404, "Transfer not found")
    if record.status != "draft": raise HTTPException(409, "Only draft transfers may be approved")
    record.status = "approved"; record.approved_by = tenant.auth.user.id; record.approved_at = datetime.now(UTC); await _commit(session); return record


@router.post("/api/v1/stock-transfers/{transfer_id}/dispatch")
async def dispatch_transfer(transfer_id: UUID, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("stock_transfers.dispatch")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(StockTransfer).where(StockTransfer.id == transfer_id, StockTransfer.organization_id == tenant.organization_id).with_for_update())
    if record is None: raise HTTPException(404, "Transfer not found")
    if record.status != "approved": raise HTTPException(409, "Transfer must be approved before dispatch")
    items = list((await session.scalars(select(StockTransferItem).where(StockTransferItem.transfer_id == transfer_id, StockTransferItem.organization_id == tenant.organization_id))).all())
    for item in items:
        balance = await session.scalar(select(StockBalance).where(StockBalance.organization_id == tenant.organization_id, StockBalance.warehouse_id == record.source_warehouse_id, StockBalance.product_id == item.product_id, StockBalance.variant_id == item.variant_id, StockBalance.location_id == item.source_location_id).with_for_update())
        if balance is None: raise HTTPException(409, "Insufficient stock to dispatch transfer")
        item.unit_cost = balance.average_cost
        unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == item.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
        product = await _get_product(session, tenant.organization_id, item.product_id)
        product_unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id))
        qty = item.base_quantity * product_unit.factor_to_base / unit.factor_to_base
        await post_movement(session, organization_id=tenant.organization_id, warehouse_id=record.source_warehouse_id, product_id=item.product_id, variant_id=item.variant_id, location_id=item.source_location_id, unit_id=item.unit_id, quantity=qty, movement_type="transfer_out", idempotency_key=f"transfer:{record.id}:{item.id}:out", user_id=tenant.auth.user.id, stock_sign=-1, unit_cost=item.unit_cost, reference_type="transfer", reference_id=record.id, cost_is_product_unit=True)
    record.status = "in_transit"; record.dispatched_at = datetime.now(UTC); await _commit(session); return record


@router.post("/api/v1/stock-transfers/{transfer_id}/receive")
async def receive_transfer(transfer_id: UUID, receipt: TransferReceipt, organization_id: UUID = Query(), tenant: TenantAuthorizationContext = Depends(_require_org_scope("stock_transfers.receive")), session: AsyncSession = Depends(get_session)):
    record = await session.scalar(select(StockTransfer).where(StockTransfer.id == transfer_id, StockTransfer.organization_id == tenant.organization_id).with_for_update())
    if record is None: raise HTTPException(404, "Transfer not found")
    if record.status not in {"in_transit", "partially_received"}: raise HTTPException(409, "Transfer is not in transit")
    item = await session.scalar(select(StockTransferItem).where(StockTransferItem.id == receipt.item_id, StockTransferItem.transfer_id == transfer_id, StockTransferItem.organization_id == tenant.organization_id).with_for_update())
    if item is None: raise HTTPException(404, "Transfer item not found")
    duplicate = await session.scalar(select(StockMovement).where(StockMovement.organization_id == tenant.organization_id, StockMovement.idempotency_key == receipt.idempotency_key))
    if duplicate is not None:
        if duplicate.reference_type != "transfer" or duplicate.reference_id != transfer_id or duplicate.product_id != item.product_id or duplicate.quantity != receipt.quantity:
            raise HTTPException(409, "Idempotency key was already used for a different stock operation")
        return {"transfer": record, "movement": duplicate}
    remaining = item.quantity-item.received_quantity
    if receipt.quantity > remaining: raise HTTPException(422, "Received quantity exceeds dispatched quantity")
    unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == item.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
    product = await _get_product(session, tenant.organization_id, item.product_id)
    product_unit = await session.scalar(select(UnitOfMeasure).where(UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == tenant.organization_id))
    base = receipt.quantity*unit.factor_to_base/product_unit.factor_to_base
    await post_movement(session, organization_id=tenant.organization_id, warehouse_id=record.destination_warehouse_id, product_id=item.product_id, variant_id=item.variant_id, location_id=item.destination_location_id, unit_id=item.unit_id, quantity=receipt.quantity, movement_type="transfer_in", idempotency_key=receipt.idempotency_key, user_id=tenant.auth.user.id, unit_cost=item.unit_cost, reference_type="transfer", reference_id=record.id, cost_is_product_unit=True)
    item.received_quantity += receipt.quantity; item.received_base_quantity += base
    all_items = list((await session.scalars(select(StockTransferItem).where(StockTransferItem.transfer_id == transfer_id, StockTransferItem.organization_id == tenant.organization_id))).all())
    complete = all(line.received_quantity == line.quantity for line in all_items)
    record.status = "completed" if complete else "partially_received"
    if complete: record.completed_at = datetime.now(UTC)
    await _commit(session); return {"transfer": record, "item": item}
