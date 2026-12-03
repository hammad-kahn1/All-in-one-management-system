"""Transactional inventory posting helpers. Stock balances are only changed here."""

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Organization, Product, ProductVariant, StockBalance, StockMovement, UnitOfMeasure, Warehouse,
)


async def post_movement(
    session: AsyncSession, *, organization_id: UUID, warehouse_id: UUID,
    product_id: UUID, variant_id: UUID | None, location_id: UUID | None,
    unit_id: UUID, quantity: Decimal, movement_type: str, idempotency_key: str,
    user_id: UUID | None, stock_sign: int = 1, reserved_sign: int = 0,
    unit_cost: Decimal | None = None, reference_type: str | None = None,
    reference_id: UUID | None = None, notes: str | None = None,
    cost_is_product_unit: bool = False,
) -> StockMovement:
    """Serialize tenant stock operations, validate dimensions and append one ledger event."""
    def idempotent_result(prior: StockMovement) -> StockMovement:
        if (
            prior.warehouse_id != warehouse_id or prior.product_id != product_id
            or prior.variant_id != variant_id or prior.location_id != location_id
            or prior.unit_id != unit_id or prior.quantity != quantity
            or prior.movement_type != movement_type
            or prior.reference_type != reference_type or prior.reference_id != reference_id
            or (stock_sign > 0 and unit_cost is not None and cost_is_product_unit and prior.unit_cost != unit_cost)
            or (stock_sign > 0 and unit_cost is not None and not cost_is_product_unit and prior.details.get("input_unit_cost") != str(unit_cost))
        ):
            raise HTTPException(409, "Idempotency key was already used for a different stock operation")
        return prior

    prior = await session.scalar(select(StockMovement).where(
        StockMovement.organization_id == organization_id,
        StockMovement.idempotency_key == idempotency_key,
    ))
    if prior is not None:
        return idempotent_result(prior)

    # A tenant-row lock serializes creation as well as updates of nullable-key balances.
    if await session.scalar(select(Organization.id).where(
        Organization.id == organization_id
    ).with_for_update()) is None:
        raise HTTPException(404, "Organization not found")
    prior = await session.scalar(select(StockMovement).where(
        StockMovement.organization_id == organization_id,
        StockMovement.idempotency_key == idempotency_key,
    ))
    if prior is not None:
        return idempotent_result(prior)
    warehouse = await session.scalar(select(Warehouse).where(
        Warehouse.id == warehouse_id, Warehouse.organization_id == organization_id,
        Warehouse.is_active.is_(True), Warehouse.archived_at.is_(None),
    ))
    product = await session.scalar(select(Product).where(
        Product.id == product_id, Product.organization_id == organization_id,
        Product.status == "active", Product.archived_at.is_(None),
    ))
    if warehouse is None or product is None:
        raise HTTPException(404, "Active warehouse or product not found")
    if variant_id is not None and await session.scalar(select(ProductVariant.id).where(
        ProductVariant.id == variant_id, ProductVariant.organization_id == organization_id,
        ProductVariant.product_id == product_id, ProductVariant.status == "active",
        ProductVariant.archived_at.is_(None),
    )) is None:
        raise HTTPException(404, "Active product variant not found")
    input_unit = await session.scalar(select(UnitOfMeasure).where(
        UnitOfMeasure.id == unit_id, UnitOfMeasure.organization_id == organization_id,
        UnitOfMeasure.status == "active",
    ))
    product_unit = await session.scalar(select(UnitOfMeasure).where(
        UnitOfMeasure.id == product.unit_id, UnitOfMeasure.organization_id == organization_id,
        UnitOfMeasure.status == "active",
    ))
    if input_unit is None or product_unit is None or input_unit.dimension != product_unit.dimension:
        raise HTTPException(422, "Quantity unit is incompatible with the product unit")
    if location_id is not None:
        from app.models import WarehouseLocation
        location = await session.scalar(select(WarehouseLocation.id).where(
            WarehouseLocation.id == location_id,
            WarehouseLocation.organization_id == organization_id,
            WarehouseLocation.warehouse_id == warehouse_id,
            WarehouseLocation.is_active.is_(True),
        ))
        if location is None:
            raise HTTPException(422, "Storage location does not belong to this warehouse")
    base_quantity = quantity * input_unit.factor_to_base / product_unit.factor_to_base
    input_unit_cost = unit_cost
    normalized_unit_cost = (
        unit_cost if unit_cost is None or cost_is_product_unit
        else unit_cost * product_unit.factor_to_base / input_unit.factor_to_base
    )
    balance = await session.scalar(select(StockBalance).where(
        StockBalance.organization_id == organization_id,
        StockBalance.warehouse_id == warehouse_id,
        StockBalance.product_id == product_id,
        StockBalance.variant_id == variant_id,
        StockBalance.location_id == location_id,
    ).with_for_update())
    if balance is None:
        balance = StockBalance(
            organization_id=organization_id, warehouse_id=warehouse_id,
            product_id=product_id, variant_id=variant_id, location_id=location_id,
            on_hand=Decimal("0"), reserved=Decimal("0"), average_cost=Decimal("0"),
        )
        session.add(balance)
        await session.flush()

    stock_delta = base_quantity * stock_sign
    reserved_delta = base_quantity * reserved_sign
    next_on_hand = balance.on_hand + stock_delta
    next_reserved = balance.reserved + reserved_delta
    if next_on_hand < 0:
        raise HTTPException(409, "Insufficient stock")
    if next_reserved < 0 or next_reserved > next_on_hand:
        raise HTTPException(409, "Insufficient available stock")

    if stock_sign < 0:
        normalized_unit_cost = balance.average_cost
    if stock_sign > 0 and normalized_unit_cost is not None and stock_delta > 0:
        old_value = balance.on_hand * balance.average_cost
        balance.average_cost = (old_value + stock_delta * normalized_unit_cost) / next_on_hand if next_on_hand else Decimal("0")
    balance.on_hand = next_on_hand
    balance.reserved = next_reserved
    movement = StockMovement(
        organization_id=organization_id, warehouse_id=warehouse_id, product_id=product_id,
        variant_id=variant_id, location_id=location_id, unit_id=unit_id,
        movement_type=movement_type, quantity=quantity, base_quantity=base_quantity,
        stock_delta=stock_delta, reserved_delta=reserved_delta, unit_cost=normalized_unit_cost,
        reference_type=reference_type, reference_id=reference_id,
        idempotency_key=idempotency_key, notes=notes,
        details={"input_unit_cost": str(input_unit_cost)} if input_unit_cost is not None and not cost_is_product_unit else {},
        created_by=user_id,
    )
    session.add(movement)
    await session.flush()
    return movement
