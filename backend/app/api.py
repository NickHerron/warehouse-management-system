from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.errors import DomainError
from app.models import Location, Notification, ReorderRule, Reservation, Sku, StockMovement
from app.schemas import (
    AdjustCommand,
    BalanceOut,
    CommandResult,
    HealthOut,
    LocationCreate,
    LocationOut,
    MoveCommand,
    MovementOut,
    NotificationOut,
    PickCommand,
    ReceiveCommand,
    ReleaseCommand,
    ReorderRuleIn,
    ReorderRuleOut,
    ReserveCommand,
    ScanLookupOut,
    ShipCommand,
    ShipmentCreate,
    ShipmentOut,
    SkuCreate,
    SkuOut,
    SkuUpdate,
)
from app.serialize import balance_out, load_balances, movement_out, shipment_out
from app.services import catalog, inventory, reorder, reports, scan

router = APIRouter(prefix="/api")


def _raise(exc: DomainError) -> None:
    raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    settings = get_settings()
    db.execute(text("SELECT 1"))
    return HealthOut(
        status="ok",
        warehouse=settings.warehouse_name,
        timezone=settings.plant_timezone,
        database="postgresql",
    )


@router.get("/meta")
def meta() -> dict:
    settings = get_settings()
    return {
        "product": "Dockline",
        "warehouse": settings.warehouse_name,
        "warehouse_code": settings.warehouse_code,
        "timezone": settings.plant_timezone,
        "auth": "Local demo. No multi-user authentication.",
    }


@router.get("/reservations")
def get_reservations(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Reservation).where(Reservation.status == "open").order_by(Reservation.id.desc()))
    out = []
    for row in rows:
        sku = db.get(Sku, row.sku_id)
        location = db.get(Location, row.location_id)
        out.append(
            {
                "id": row.id,
                "sku_id": row.sku_id,
                "sku_code": sku.sku_code if sku else None,
                "location_id": row.location_id,
                "location_code": location.code if location else None,
                "quantity": row.quantity,
                "shipment_line_id": row.shipment_line_id,
                "status": row.status,
                "created_at": row.created_at.isoformat(),
            }
        )
    return out


@router.get("/skus", response_model=list[SkuOut])
def get_skus(active_only: bool = False, db: Session = Depends(get_db)) -> list[SkuOut]:
    return [SkuOut.model_validate(sku) for sku in catalog.list_skus(db, active_only=active_only)]


@router.post("/skus", response_model=SkuOut, status_code=201)
def post_sku(payload: SkuCreate, db: Session = Depends(get_db)) -> SkuOut:
    try:
        sku = catalog.create_sku(db, payload)
        db.commit()
        db.refresh(sku)
        return SkuOut.model_validate(sku)
    except DomainError as exc:
        db.rollback()
        _raise(exc)
        raise


@router.patch("/skus/{sku_id}", response_model=SkuOut)
def patch_sku(sku_id: int, payload: SkuUpdate, db: Session = Depends(get_db)) -> SkuOut:
    try:
        sku = catalog.update_sku(db, sku_id, payload)
        db.commit()
        db.refresh(sku)
        return SkuOut.model_validate(sku)
    except DomainError as exc:
        db.rollback()
        _raise(exc)
        raise


@router.get("/locations", response_model=list[LocationOut])
def get_locations(db: Session = Depends(get_db)) -> list[LocationOut]:
    return [LocationOut.model_validate(location) for location in catalog.list_locations(db)]


@router.post("/locations", response_model=LocationOut, status_code=201)
def post_location(payload: LocationCreate, db: Session = Depends(get_db)) -> LocationOut:
    try:
        location = catalog.create_location(db, payload)
        db.commit()
        db.refresh(location)
        return LocationOut.model_validate(location)
    except DomainError as exc:
        db.rollback()
        _raise(exc)
        raise


@router.get("/inventory", response_model=list[BalanceOut])
def get_inventory(
    sku_id: int | None = None,
    location_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[BalanceOut]:
    return [balance_out(row) for row in load_balances(db, sku_id=sku_id, location_id=location_id)]


@router.patch("/inventory")
def reject_inventory_edit() -> None:
    raise HTTPException(
        status_code=405,
        detail={
            "code": "ledger_required",
            "message": "On-hand quantity cannot be edited directly. Post a receive, move, adjust, pick, or ship command.",
        },
    )


@router.get("/shipments", response_model=list[ShipmentOut])
def get_shipments(direction: str | None = Query(default=None), db: Session = Depends(get_db)) -> list[ShipmentOut]:
    return [shipment_out(shipment) for shipment in catalog.list_shipments(db, direction=direction)]


@router.get("/shipments/{shipment_id}", response_model=ShipmentOut)
def get_shipment(shipment_id: int, db: Session = Depends(get_db)) -> ShipmentOut:
    try:
        return shipment_out(catalog.get_shipment(db, shipment_id))
    except DomainError as exc:
        _raise(exc)
        raise


@router.post("/shipments", response_model=ShipmentOut, status_code=201)
def post_shipment(payload: ShipmentCreate, db: Session = Depends(get_db)) -> ShipmentOut:
    try:
        shipment = catalog.create_shipment(db, payload)
        db.commit()
        return shipment_out(catalog.get_shipment(db, shipment.id))
    except DomainError as exc:
        db.rollback()
        _raise(exc)
        raise


@router.post("/reorder-rules", status_code=201)
def post_reorder_rule(payload: ReorderRuleIn, db: Session = Depends(get_db)) -> dict:
    try:
        rule = catalog.upsert_reorder_rule(db, payload)
        db.commit()
        sku = db.get(Sku, rule.sku_id)
        return {
            "id": rule.id,
            "sku_id": rule.sku_id,
            "sku_code": sku.sku_code if sku else None,
            "min_qty": rule.min_qty,
            "reorder_qty": rule.reorder_qty,
            "target_qty": rule.target_qty,
            "active": rule.active,
        }
    except DomainError as exc:
        db.rollback()
        _raise(exc)
        raise


@router.get("/reorder-rules")
def get_reorder_rules(db: Session = Depends(get_db)) -> list[dict]:
    rules = db.query(ReorderRule).all()
    out = []
    for rule in rules:
        sku = db.get(Sku, rule.sku_id)
        out.append(
            {
                "id": rule.id,
                "sku_id": rule.sku_id,
                "sku_code": sku.sku_code if sku else None,
                "min_qty": rule.min_qty,
                "reorder_qty": rule.reorder_qty,
                "target_qty": rule.target_qty,
                "active": rule.active,
            }
        )
    return out


@router.get("/reorder", response_model=list[ReorderRuleOut])
def get_reorder(db: Session = Depends(get_db)) -> list[ReorderRuleOut]:
    return reorder.list_reorder(db)


def _notification_out(db: Session, note: Notification) -> NotificationOut:
    sku = db.get(Sku, note.sku_id)
    assert sku is not None
    return NotificationOut(
        id=note.id,
        kind=note.kind,
        sku_id=note.sku_id,
        sku_code=sku.sku_code,
        sku_name=sku.name,
        severity=note.severity,
        title=note.title,
        body=note.body,
        available_qty=note.available_qty,
        threshold_qty=note.threshold_qty,
        suggested_qty=note.suggested_qty,
        created_at=note.created_at,
        acknowledged_at=note.acknowledged_at,
        resolved_at=note.resolved_at,
    )


@router.get("/notifications", response_model=list[NotificationOut])
def get_notifications(
    include_resolved: bool = False,
    db: Session = Depends(get_db),
) -> list[NotificationOut]:
    return [_notification_out(db, note) for note in reorder.list_notifications(db, include_resolved=include_resolved)]


@router.post("/notifications/{notification_id}/ack", response_model=NotificationOut)
def ack_notification(notification_id: int, db: Session = Depends(get_db)) -> NotificationOut:
    note = db.get(Notification, notification_id)
    if note is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Notification was not found"})
    if note.acknowledged_at is None:
        note.acknowledged_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(note)
    return _notification_out(db, note)


@router.get("/scan/lookup", response_model=ScanLookupOut)
def scan_lookup(code: str = Query(min_length=1, max_length=64), db: Session = Depends(get_db)) -> ScanLookupOut:
    try:
        return scan.lookup(db, code)
    except DomainError as exc:
        _raise(exc)
        raise


@router.post("/scan/decode", response_model=ScanLookupOut)
async def scan_decode(file: UploadFile = File(...), db: Session = Depends(get_db)) -> ScanLookupOut:
    payload = await file.read()
    try:
        code = scan.decode_image(payload, file.content_type)
        return scan.lookup(db, code)
    except DomainError as exc:
        _raise(exc)
        raise


def _run_command(db: Session, command_name: str, payload: dict, key: str | None, execute) -> CommandResult:
    try:
        result = inventory.replay_or_store(
            db,
            key=key,
            command_name=command_name,
            payload=payload,
            execute=execute,
        )
        db.commit()
        return result
    except DomainError as exc:
        db.rollback()
        _raise(exc)
        raise


@router.get("/movements", response_model=list[MovementOut])
def get_movements(
    sku_id: int | None = None,
    movement_type: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[MovementOut]:
    stmt = (
        select(StockMovement)
        .options(
            selectinload(StockMovement.sku),
            selectinload(StockMovement.from_location),
            selectinload(StockMovement.to_location),
        )
        .order_by(StockMovement.occurred_at.desc(), StockMovement.id.desc())
        .limit(limit)
    )
    if sku_id is not None:
        stmt = stmt.where(StockMovement.sku_id == sku_id)
    if movement_type:
        stmt = stmt.where(StockMovement.movement_type == movement_type.upper())
    return [movement_out(row) for row in db.scalars(stmt).unique()]


@router.post("/commands/receive", response_model=CommandResult)
def post_receive(
    payload: ReceiveCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    return _run_command(
        db,
        "receive",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.receive(db, payload, key),
    )


@router.post("/commands/putaway", response_model=CommandResult)
def post_putaway(
    payload: MoveCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    payload.movement_type = "PUTAWAY"
    return _run_command(
        db,
        "putaway",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.move(db, payload, key),
    )


@router.post("/commands/move", response_model=CommandResult)
def post_move(
    payload: MoveCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    payload.movement_type = "MOVE"
    return _run_command(
        db,
        "move",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.move(db, payload, key),
    )


@router.post("/commands/reserve", response_model=CommandResult)
def post_reserve(
    payload: ReserveCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    return _run_command(
        db,
        "reserve",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.reserve(db, payload, key),
    )


@router.post("/commands/release", response_model=CommandResult)
def post_release(
    payload: ReleaseCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    return _run_command(
        db,
        "release",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.release(db, payload, key),
    )


@router.post("/commands/pick", response_model=CommandResult)
def post_pick(
    payload: PickCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    return _run_command(
        db,
        "pick",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.pick(db, payload, key),
    )


@router.post("/commands/ship", response_model=CommandResult)
def post_ship(
    payload: ShipCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    return _run_command(
        db,
        "ship",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.ship(db, payload, key),
    )


@router.post("/commands/adjust", response_model=CommandResult)
def post_adjust(
    payload: AdjustCommand,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CommandResult:
    return _run_command(
        db,
        "adjust",
        payload.model_dump(mode="json"),
        idempotency_key,
        lambda key: inventory.adjust(db, payload, key),
    )


@router.get("/reports/on-hand")
def report_on_hand(db: Session = Depends(get_db)) -> dict:
    return reports.on_hand_report(db)


@router.get("/reports/movements")
def report_movements(
    sku_id: int | None = None,
    movement_type: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[dict]:
    return reports.movement_history(db, sku_id=sku_id, movement_type=movement_type, limit=limit)


@router.get("/reports/slow-movers")
def report_slow_movers(days: int = Query(default=30, ge=1, le=365), db: Session = Depends(get_db)) -> list[dict]:
    return reports.slow_movers(db, days=days)


@router.get("/reports/aging")
def report_aging(db: Session = Depends(get_db)) -> list[dict]:
    return reports.aging_report(db)
