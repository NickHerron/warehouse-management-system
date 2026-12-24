from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.errors import ConflictError, DomainError, NotFoundError
from app.models import Location, ReorderRule, Shipment, ShipmentLine, Sku
from app.schemas import LocationCreate, ReorderRuleIn, ShipmentCreate, SkuCreate, SkuUpdate


def list_skus(db: Session, active_only: bool = False) -> list[Sku]:
    stmt = select(Sku).order_by(Sku.sku_code)
    if active_only:
        stmt = stmt.where(Sku.active.is_(True))
    return list(db.scalars(stmt))


def get_sku(db: Session, sku_id: int) -> Sku:
    sku = db.get(Sku, sku_id)
    if sku is None:
        raise NotFoundError(f"SKU {sku_id} was not found")
    return sku


def create_sku(db: Session, payload: SkuCreate) -> Sku:
    sku = Sku(
        sku_code=payload.sku_code.upper(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        unit=payload.unit.strip(),
        barcode=payload.barcode.upper() if payload.barcode else None,
        active=payload.active,
    )
    db.add(sku)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("SKU code or barcode already exists") from exc
    return sku


def update_sku(db: Session, sku_id: int, payload: SkuUpdate) -> Sku:
    sku = get_sku(db, sku_id)
    data = payload.model_dump(exclude_unset=True)
    if "barcode" in data and data["barcode"] is not None:
        data["barcode"] = data["barcode"].strip().upper() or None
    for key, value in data.items():
        setattr(sku, key, value)
    sku.updated_at = datetime.now(timezone.utc)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("SKU code or barcode already exists") from exc
    return sku


def list_locations(db: Session) -> list[Location]:
    return list(db.scalars(select(Location).order_by(Location.zone, Location.aisle, Location.bin, Location.code)))


def get_location(db: Session, location_id: int) -> Location:
    location = db.get(Location, location_id)
    if location is None:
        raise NotFoundError(f"Location {location_id} was not found")
    return location


def create_location(db: Session, payload: LocationCreate) -> Location:
    location = Location(
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        zone=payload.zone.strip().upper(),
        aisle=payload.aisle.strip().upper() if payload.aisle else None,
        bin=payload.bin.strip().upper() if payload.bin else None,
        location_type=payload.location_type,
        active=payload.active,
    )
    db.add(location)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Location code already exists") from exc
    return location


def list_shipments(db: Session, direction: str | None = None) -> list[Shipment]:
    stmt = (
        select(Shipment)
        .options(selectinload(Shipment.lines).selectinload(ShipmentLine.sku))
        .order_by(Shipment.created_at.desc())
    )
    if direction:
        stmt = stmt.where(Shipment.direction == direction)
    return list(db.scalars(stmt).unique())


def get_shipment(db: Session, shipment_id: int) -> Shipment:
    shipment = db.scalar(
        select(Shipment)
        .options(selectinload(Shipment.lines).selectinload(ShipmentLine.sku))
        .where(Shipment.id == shipment_id)
    )
    if shipment is None:
        raise NotFoundError(f"Shipment {shipment_id} was not found")
    return shipment


def create_shipment(db: Session, payload: ShipmentCreate) -> Shipment:
    status = "expected" if payload.direction == "inbound" else "open"
    shipment = Shipment(
        shipment_number=payload.shipment_number.strip().upper(),
        direction=payload.direction,
        status=status,
        partner_name=payload.partner_name.strip(),
        expected_at=payload.expected_at,
        notes=payload.notes.strip(),
    )
    db.add(shipment)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Shipment number already exists") from exc

    seen: set[int] = set()
    for line in payload.lines:
        if line.sku_id in seen:
            raise DomainError("A shipment cannot repeat the same SKU on two lines")
        seen.add(line.sku_id)
        sku = get_sku(db, line.sku_id)
        if not sku.active:
            raise DomainError(f"SKU {sku.sku_code} is inactive")
        db.add(ShipmentLine(shipment_id=shipment.id, sku_id=line.sku_id, quantity=line.quantity))
    db.flush()
    return get_shipment(db, shipment.id)


def upsert_reorder_rule(db: Session, payload: ReorderRuleIn) -> ReorderRule:
    get_sku(db, payload.sku_id)
    if payload.target_qty is not None and payload.target_qty < payload.min_qty:
        raise DomainError("target_qty must be greater than or equal to min_qty")
    rule = db.scalar(select(ReorderRule).where(ReorderRule.sku_id == payload.sku_id))
    if rule is None:
        rule = ReorderRule(sku_id=payload.sku_id)
        db.add(rule)
    rule.min_qty = payload.min_qty
    rule.reorder_qty = payload.reorder_qty
    rule.target_qty = payload.target_qty
    rule.active = payload.active
    db.flush()
    return rule
