from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import InventoryBalance, Location, Shipment, Sku, StockMovement
from app.schemas import BalanceOut, MovementOut, ShipmentLineOut, ShipmentOut


def balance_out(row: InventoryBalance) -> BalanceOut:
    return BalanceOut(
        sku_id=row.sku_id,
        sku_code=row.sku.sku_code,
        sku_name=row.sku.name,
        unit=row.sku.unit,
        location_id=row.location_id,
        location_code=row.location.code,
        zone=row.location.zone,
        location_type=row.location.location_type,
        on_hand=row.on_hand,
        reserved=row.reserved,
        available=row.on_hand - row.reserved,
        updated_at=row.updated_at,
    )


def movement_out(row: StockMovement) -> MovementOut:
    return MovementOut(
        id=row.id,
        occurred_at=row.occurred_at,
        movement_type=row.movement_type,
        sku_id=row.sku_id,
        sku_code=row.sku.sku_code,
        from_location_id=row.from_location_id,
        from_location_code=row.from_location.code if row.from_location else None,
        to_location_id=row.to_location_id,
        to_location_code=row.to_location.code if row.to_location else None,
        quantity=row.quantity,
        reason_code=row.reason_code,
        reference_type=row.reference_type,
        reference_id=row.reference_id,
        idempotency_key=row.idempotency_key,
        actor=row.actor,
        notes=row.notes,
    )


def shipment_out(shipment: Shipment) -> ShipmentOut:
    lines = []
    for line in shipment.lines:
        lines.append(
            ShipmentLineOut(
                id=line.id,
                sku_id=line.sku_id,
                sku_code=line.sku.sku_code,
                sku_name=line.sku.name,
                unit=line.sku.unit,
                quantity=line.quantity,
                quantity_processed=line.quantity_processed,
                quantity_remaining=line.quantity - line.quantity_processed,
            )
        )
    return ShipmentOut(
        id=shipment.id,
        shipment_number=shipment.shipment_number,
        direction=shipment.direction,
        status=shipment.status,
        partner_name=shipment.partner_name,
        expected_at=shipment.expected_at,
        notes=shipment.notes,
        created_at=shipment.created_at,
        updated_at=shipment.updated_at,
        lines=lines,
    )


def load_balances(db: Session, sku_id: int | None = None, location_id: int | None = None) -> list[InventoryBalance]:
    stmt = select(InventoryBalance).join(InventoryBalance.sku).join(InventoryBalance.location)
    if sku_id is not None:
        stmt = stmt.where(InventoryBalance.sku_id == sku_id)
    if location_id is not None:
        stmt = stmt.where(InventoryBalance.location_id == location_id)
    stmt = stmt.order_by(Sku.sku_code, Location.code)
    return list(db.scalars(stmt).unique())
