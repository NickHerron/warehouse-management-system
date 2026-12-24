"""Transactional inventory commands.

Every on-hand change writes a ledger row and updates balances in the same
database transaction. Direct quantity edits are not part of this service.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.errors import ConflictError, DomainError, NotFoundError
from app.models import (
    CycleCount,
    IdempotencyRecord,
    InventoryBalance,
    Location,
    Reservation,
    Shipment,
    ShipmentLine,
    Sku,
    StockMovement,
)
from app.schemas import (
    AdjustCommand,
    BalanceOut,
    CommandResult,
    MoveCommand,
    PickCommand,
    ReceiveCommand,
    ReleaseCommand,
    ReserveCommand,
    ShipCommand,
)
from app.serialize import balance_out, load_balances, movement_out
from app.services.reorder import evaluate_notifications

ADJUST_REASONS = {"CYCLE_COUNT", "DAMAGE", "FOUND", "SHRINK", "DATA_CORRECTION"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_sku(db: Session, sku_id: int) -> Sku:
    sku = db.get(Sku, sku_id)
    if sku is None:
        raise NotFoundError(f"SKU {sku_id} was not found")
    if not sku.active:
        raise DomainError(f"SKU {sku.sku_code} is inactive")
    return sku


def _require_location(db: Session, location_id: int) -> Location:
    location = db.get(Location, location_id)
    if location is None:
        raise DomainError(f"Location {location_id} is not a valid warehouse location", code="invalid_location")
    if not location.active:
        raise DomainError(f"Location {location.code} is inactive", code="invalid_location")
    return location


def _lock_balance(db: Session, sku_id: int, location_id: int) -> InventoryBalance:
    balance = db.scalar(
        select(InventoryBalance)
        .where(InventoryBalance.sku_id == sku_id, InventoryBalance.location_id == location_id)
        .with_for_update()
    )
    if balance is None:
        balance = InventoryBalance(sku_id=sku_id, location_id=location_id, on_hand=0, reserved=0)
        db.add(balance)
        db.flush()
        balance = db.scalar(
            select(InventoryBalance)
            .where(InventoryBalance.sku_id == sku_id, InventoryBalance.location_id == location_id)
            .with_for_update()
        )
    assert balance is not None
    return balance


def _lock_pair(db: Session, sku_id: int, first_location_id: int, second_location_id: int) -> tuple[InventoryBalance, InventoryBalance]:
    ordered = sorted({first_location_id, second_location_id})
    locked = {location_id: _lock_balance(db, sku_id, location_id) for location_id in ordered}
    return locked[first_location_id], locked[second_location_id]


def _available(balance: InventoryBalance) -> int:
    return balance.on_hand - balance.reserved


def _write_movement(
    db: Session,
    *,
    movement_type: str,
    sku_id: int,
    quantity: int,
    actor: str,
    notes: str,
    occurred_at: datetime | None,
    from_location_id: int | None = None,
    to_location_id: int | None = None,
    reason_code: str | None = None,
    reference_type: str | None = None,
    reference_id: int | None = None,
    idempotency_key: str | None = None,
) -> StockMovement:
    movement = StockMovement(
        occurred_at=occurred_at or _now(),
        movement_type=movement_type,
        sku_id=sku_id,
        from_location_id=from_location_id,
        to_location_id=to_location_id,
        quantity=quantity,
        reason_code=reason_code,
        reference_type=reference_type,
        reference_id=reference_id,
        idempotency_key=idempotency_key,
        actor=actor.strip() or "operator",
        notes=notes.strip(),
    )
    db.add(movement)
    db.flush()
    db.refresh(movement)
    return db.scalar(
        select(StockMovement)
        .options(
            selectinload(StockMovement.sku),
            selectinload(StockMovement.from_location),
            selectinload(StockMovement.to_location),
        )
        .where(StockMovement.id == movement.id)
    )


def _balances_for(db: Session, sku_id: int) -> list[BalanceOut]:
    rows = load_balances(db, sku_id=sku_id)
    for row in rows:
        db.refresh(row)
        _ = row.sku, row.location
    return [balance_out(row) for row in load_balances(db, sku_id=sku_id)]


def _result(db: Session, movement: StockMovement, extra: dict | None = None) -> CommandResult:
    return CommandResult(movement=movement_out(movement), balances=_balances_for(db, movement.sku_id), extra=extra or {})


def _shipment_line(db: Session, shipment_id: int | None, shipment_line_id: int | None, sku_id: int, direction: str) -> tuple[Shipment | None, ShipmentLine | None]:
    if shipment_id is None and shipment_line_id is None:
        return None, None
    line = None
    shipment = None
    if shipment_line_id is not None:
        line = db.get(ShipmentLine, shipment_line_id)
        if line is None:
            raise NotFoundError(f"Shipment line {shipment_line_id} was not found")
        shipment = db.get(Shipment, line.shipment_id)
    elif shipment_id is not None:
        shipment = db.get(Shipment, shipment_id)
        if shipment is None:
            raise NotFoundError(f"Shipment {shipment_id} was not found")
        line = db.scalar(
            select(ShipmentLine).where(ShipmentLine.shipment_id == shipment.id, ShipmentLine.sku_id == sku_id)
        )
        if line is None:
            raise DomainError("Shipment has no line for this SKU")
    assert shipment is not None and line is not None
    if shipment.direction != direction:
        raise DomainError(f"Shipment {shipment.shipment_number} is not {direction}")
    if shipment.status == "cancelled":
        raise ConflictError(f"Shipment {shipment.shipment_number} is cancelled")
    if line.sku_id != sku_id:
        raise DomainError("Shipment line SKU does not match the command SKU")
    return shipment, line


def _refresh_inbound_status(shipment: Shipment) -> None:
    processed = [line.quantity_processed for line in shipment.lines]
    expected = [line.quantity for line in shipment.lines]
    if all(done >= need for done, need in zip(processed, expected, strict=True)):
        shipment.status = "received"
    elif any(done > 0 for done in processed):
        shipment.status = "receiving"
    else:
        shipment.status = "expected"
    shipment.updated_at = _now()


def _refresh_outbound_status(db: Session, shipment: Shipment) -> None:
    if all(line.quantity_processed >= line.quantity for line in shipment.lines):
        shipment.status = "shipped"
    elif any(line.quantity_processed > 0 for line in shipment.lines):
        shipment.status = "shipping"
    else:
        open_reservations = db.scalar(
            select(Reservation.id)
            .join(ShipmentLine, Reservation.shipment_line_id == ShipmentLine.id)
            .where(ShipmentLine.shipment_id == shipment.id, Reservation.status == "open")
        )
        if shipment.status != "picked":
            shipment.status = "allocated" if open_reservations else "open"
    shipment.updated_at = _now()


def receive(db: Session, command: ReceiveCommand, idempotency_key: str | None = None) -> CommandResult:
    sku = _require_sku(db, command.sku_id)
    location = _require_location(db, command.location_id)
    if location.location_type != "receiving":
        raise DomainError("Receipts must land on a receiving location", code="invalid_location")

    shipment, line = _shipment_line(db, command.shipment_id, command.shipment_line_id, sku.id, "inbound")
    if line is not None:
        remaining = line.quantity - line.quantity_processed
        if command.quantity > remaining:
            raise ConflictError(
                f"Receive quantity {command.quantity} exceeds remaining line quantity {remaining}",
                code="over_receipt",
            )

    balance = _lock_balance(db, sku.id, location.id)
    balance.on_hand += command.quantity
    balance.updated_at = _now()

    if line is not None and shipment is not None:
        line.quantity_processed += command.quantity
        db.flush()
        db.refresh(shipment)
        shipment = db.scalar(select(Shipment).options(selectinload(Shipment.lines)).where(Shipment.id == shipment.id))
        assert shipment is not None
        _refresh_inbound_status(shipment)

    movement = _write_movement(
        db,
        movement_type="RECEIVE",
        sku_id=sku.id,
        quantity=command.quantity,
        actor=command.actor,
        notes=command.notes,
        occurred_at=command.occurred_at,
        to_location_id=location.id,
        reference_type="shipment" if shipment else None,
        reference_id=shipment.id if shipment else None,
        idempotency_key=idempotency_key,
    )
    return _result(db, movement)


def move(db: Session, command: MoveCommand, idempotency_key: str | None = None) -> CommandResult:
    sku = _require_sku(db, command.sku_id)
    source = _require_location(db, command.from_location_id)
    dest = _require_location(db, command.to_location_id)
    if source.id == dest.id:
        raise DomainError("Source and destination locations must differ", code="invalid_location")
    if command.movement_type == "PUTAWAY" and source.location_type != "receiving":
        raise DomainError("Putaway must start from a receiving location", code="invalid_location")
    if command.movement_type == "PUTAWAY" and dest.location_type not in {"storage", "pick", "quarantine"}:
        raise DomainError("Putaway destination must be storage, pick, or quarantine", code="invalid_location")

    source_balance, dest_balance = _lock_pair(db, sku.id, source.id, dest.id)
    if _available(source_balance) < command.quantity:
        raise ConflictError(
            f"Cannot move {command.quantity} {sku.unit} of {sku.sku_code} from {source.code}; "
            f"available quantity is {_available(source_balance)}",
            code="insufficient_stock",
        )
    source_balance.on_hand -= command.quantity
    dest_balance.on_hand += command.quantity
    source_balance.updated_at = _now()
    dest_balance.updated_at = _now()

    movement = _write_movement(
        db,
        movement_type=command.movement_type,
        sku_id=sku.id,
        quantity=command.quantity,
        actor=command.actor,
        notes=command.notes,
        occurred_at=command.occurred_at,
        from_location_id=source.id,
        to_location_id=dest.id,
        idempotency_key=idempotency_key,
    )
    return _result(db, movement)


def reserve(db: Session, command: ReserveCommand, idempotency_key: str | None = None) -> CommandResult:
    sku = _require_sku(db, command.sku_id)
    location = _require_location(db, command.location_id)
    line = None
    shipment = None
    if command.shipment_line_id is not None:
        line = db.get(ShipmentLine, command.shipment_line_id)
        if line is None:
            raise NotFoundError(f"Shipment line {command.shipment_line_id} was not found")
        shipment = db.get(Shipment, line.shipment_id)
        if shipment is None or shipment.direction != "outbound":
            raise DomainError("Reservations can attach only to outbound shipment lines")
        if line.sku_id != sku.id:
            raise DomainError("Shipment line SKU does not match the command SKU")
        remaining = line.quantity - line.quantity_processed
        already = db.scalars(
            select(Reservation).where(Reservation.shipment_line_id == line.id, Reservation.status == "open")
        )
        open_qty = sum(item.quantity for item in already)
        if command.quantity + open_qty > remaining:
            raise ConflictError("Reservation exceeds the remaining outbound quantity", code="over_reserve")

    balance = _lock_balance(db, sku.id, location.id)
    if _available(balance) < command.quantity:
        raise ConflictError(
            f"Cannot reserve {command.quantity} {sku.unit} of {sku.sku_code} at {location.code}; "
            f"available quantity is {_available(balance)}",
            code="oversell",
        )
    balance.reserved += command.quantity
    balance.updated_at = _now()
    reservation = Reservation(
        sku_id=sku.id,
        location_id=location.id,
        quantity=command.quantity,
        shipment_line_id=line.id if line else None,
        status="open",
    )
    db.add(reservation)
    db.flush()
    if shipment is not None:
        shipment.status = "allocated"
        shipment.updated_at = _now()

    movement = _write_movement(
        db,
        movement_type="RESERVE",
        sku_id=sku.id,
        quantity=command.quantity,
        actor=command.actor,
        notes=command.notes,
        occurred_at=command.occurred_at,
        from_location_id=location.id,
        reference_type="reservation",
        reference_id=reservation.id,
        idempotency_key=idempotency_key,
    )
    return _result(db, movement, extra={"reservation_id": reservation.id})


def release(db: Session, command: ReleaseCommand, idempotency_key: str | None = None) -> CommandResult:
    reservation = db.scalar(select(Reservation).where(Reservation.id == command.reservation_id).with_for_update())
    if reservation is None:
        raise NotFoundError(f"Reservation {command.reservation_id} was not found")
    if reservation.status != "open":
        raise ConflictError(f"Reservation {reservation.id} is {reservation.status}")
    balance = _lock_balance(db, reservation.sku_id, reservation.location_id)
    if balance.reserved < reservation.quantity:
        raise ConflictError("Reserved quantity is lower than the reservation")
    balance.reserved -= reservation.quantity
    balance.updated_at = _now()
    reservation.status = "released"
    movement = _write_movement(
        db,
        movement_type="RELEASE",
        sku_id=reservation.sku_id,
        quantity=reservation.quantity,
        actor=command.actor,
        notes=command.notes,
        occurred_at=command.occurred_at,
        to_location_id=reservation.location_id,
        reference_type="reservation",
        reference_id=reservation.id,
        idempotency_key=idempotency_key,
    )
    return _result(db, movement, extra={"reservation_id": reservation.id})


def pick(db: Session, command: PickCommand, idempotency_key: str | None = None) -> CommandResult:
    sku = _require_sku(db, command.sku_id)
    source = _require_location(db, command.from_location_id)
    dest = _require_location(db, command.to_location_id)
    if dest.location_type != "shipping":
        raise DomainError("Picks must land on a shipping location", code="invalid_location")
    if source.id == dest.id:
        raise DomainError("Pick source and shipping location must differ", code="invalid_location")

    reservation = None
    if command.reservation_id is not None:
        reservation = db.scalar(select(Reservation).where(Reservation.id == command.reservation_id).with_for_update())
        if reservation is None:
            raise NotFoundError(f"Reservation {command.reservation_id} was not found")
        if reservation.status != "open":
            raise ConflictError(f"Reservation {reservation.id} is {reservation.status}")
        if reservation.sku_id != sku.id or reservation.location_id != source.id:
            raise DomainError("Reservation does not match the pick SKU and location")
        if reservation.quantity != command.quantity:
            raise DomainError("Pick quantity must match the open reservation")

    source_balance, dest_balance = _lock_pair(db, sku.id, source.id, dest.id)
    if reservation is not None:
        if source_balance.reserved < command.quantity or source_balance.on_hand < command.quantity:
            raise ConflictError("Reserved stock is no longer available to pick", code="insufficient_stock")
        source_balance.reserved -= command.quantity
        reservation.status = "consumed"
    elif _available(source_balance) < command.quantity:
        raise ConflictError(
            f"Cannot pick {command.quantity} {sku.unit} of {sku.sku_code} from {source.code}; "
            f"available quantity is {_available(source_balance)}",
            code="oversell",
        )

    source_balance.on_hand -= command.quantity
    dest_balance.on_hand += command.quantity
    source_balance.updated_at = _now()
    dest_balance.updated_at = _now()

    shipment = None
    line_id = command.shipment_line_id or (reservation.shipment_line_id if reservation else None)
    if line_id is not None:
        line = db.get(ShipmentLine, line_id)
        if line is not None:
            shipment = db.get(Shipment, line.shipment_id)
            if shipment is not None:
                shipment.status = "picked"
                shipment.updated_at = _now()

    movement = _write_movement(
        db,
        movement_type="PICK",
        sku_id=sku.id,
        quantity=command.quantity,
        actor=command.actor,
        notes=command.notes,
        occurred_at=command.occurred_at,
        from_location_id=source.id,
        to_location_id=dest.id,
        reference_type="reservation" if reservation else ("shipment" if shipment else None),
        reference_id=reservation.id if reservation else (shipment.id if shipment else None),
        idempotency_key=idempotency_key,
    )
    return _result(db, movement, extra={"reservation_id": reservation.id if reservation else None})


def ship(db: Session, command: ShipCommand, idempotency_key: str | None = None) -> CommandResult:
    sku = _require_sku(db, command.sku_id)
    location = _require_location(db, command.location_id)
    if location.location_type != "shipping":
        raise DomainError("Shipments must leave from a shipping location", code="invalid_location")

    shipment, line = _shipment_line(db, command.shipment_id, command.shipment_line_id, sku.id, "outbound")
    if line is not None:
        remaining = line.quantity - line.quantity_processed
        if command.quantity > remaining:
            raise ConflictError(
                f"Ship quantity {command.quantity} exceeds remaining line quantity {remaining}",
                code="over_ship",
            )

    balance = _lock_balance(db, sku.id, location.id)
    if balance.on_hand < command.quantity or _available(balance) < command.quantity:
        raise ConflictError(
            f"Cannot ship {command.quantity} {sku.unit} of {sku.sku_code} from {location.code}; "
            f"on-hand quantity is {balance.on_hand}",
            code="oversell",
        )
    balance.on_hand -= command.quantity
    balance.updated_at = _now()

    if line is not None and shipment is not None:
        line.quantity_processed += command.quantity
        db.flush()
        shipment = db.scalar(select(Shipment).options(selectinload(Shipment.lines)).where(Shipment.id == shipment.id))
        assert shipment is not None
        _refresh_outbound_status(db, shipment)

    movement = _write_movement(
        db,
        movement_type="SHIP",
        sku_id=sku.id,
        quantity=command.quantity,
        actor=command.actor,
        notes=command.notes,
        occurred_at=command.occurred_at,
        from_location_id=location.id,
        reference_type="shipment" if shipment else None,
        reference_id=shipment.id if shipment else None,
        idempotency_key=idempotency_key,
    )
    return _result(db, movement)


def adjust(db: Session, command: AdjustCommand, idempotency_key: str | None = None) -> CommandResult:
    sku = _require_sku(db, command.sku_id)
    location = _require_location(db, command.location_id)
    if command.reason_code not in ADJUST_REASONS:
        raise DomainError("Adjustment requires a known reason code")

    balance = _lock_balance(db, sku.id, location.id)
    system_qty = balance.on_hand
    delta = command.counted_qty - system_qty
    if delta == 0:
        raise DomainError("Counted quantity matches on-hand quantity; no adjustment was posted")
    if command.counted_qty < balance.reserved:
        raise ConflictError(
            f"Counted quantity {command.counted_qty} is below reserved quantity {balance.reserved}",
            code="insufficient_stock",
        )

    balance.on_hand = command.counted_qty
    balance.updated_at = _now()
    count = CycleCount(
        location_id=location.id,
        sku_id=sku.id,
        system_qty=system_qty,
        counted_qty=command.counted_qty,
        reason_code=command.reason_code,
        actor=command.actor,
    )
    db.add(count)
    db.flush()
    movement = _write_movement(
        db,
        movement_type="ADJUST",
        sku_id=sku.id,
        quantity=abs(delta),
        actor=command.actor,
        notes=command.notes or f"Cycle count {system_qty} -> {command.counted_qty}",
        occurred_at=command.occurred_at,
        from_location_id=location.id if delta < 0 else None,
        to_location_id=location.id if delta > 0 else None,
        reason_code=command.reason_code,
        reference_type="cycle_count",
        reference_id=count.id,
        idempotency_key=idempotency_key,
    )
    count.movement_id = movement.id
    db.flush()
    return _result(db, movement, extra={"cycle_count_id": count.id, "delta": delta, "system_qty": system_qty})


def request_hash(command_name: str, payload: dict) -> str:
    encoded = json.dumps({"command": command_name, "payload": payload}, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def replay_or_store(
    db: Session,
    *,
    key: str | None,
    command_name: str,
    payload: dict,
    execute,
) -> CommandResult:
    if not key:
        result = execute(None)
        evaluate_notifications(db)
        return result

    existing = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.key == key).with_for_update())
    fingerprint = request_hash(command_name, payload)
    if existing is not None:
        if existing.request_hash != fingerprint or existing.command != command_name:
            raise ConflictError("Idempotency key was already used with a different request", code="idempotency_mismatch")
        result = CommandResult.model_validate(existing.response_json)
        result.replayed = True
        return result

    result = execute(key)
    evaluate_notifications(db)
    db.add(
        IdempotencyRecord(
            key=key,
            command=command_name,
            request_hash=fingerprint,
            response_json=result.model_dump(mode="json"),
        )
    )
    db.flush()
    return result
