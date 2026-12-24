"""Seed a single demo warehouse. Opening stock is posted through ledger commands."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import InventoryBalance, Location, ReorderRule, Shipment, ShipmentLine, Sku
from app.schemas import MoveCommand, PickCommand, ReceiveCommand, ShipCommand
from app.services import inventory
from app.services.reorder import evaluate_notifications

SKUS = [
    ("BRK-6204", "Deep groove bearing 6204", "Sealed 20 mm bore bearing", "DLBRK6204", 12, 24, 48),
    ("BRK-6205", "Deep groove bearing 6205", "Sealed 25 mm bore bearing", "DLBRK6205", 10, 20, 40),
    ("FST-M8-25", "Hex bolt M8x25", "Zinc plated grade 8.8", "DLFSTM825", 80, 200, 400),
    ("FST-M8-N", "Hex nut M8", "Zinc plated", "DLFSTM8N", 80, 200, 400),
    ("FLT-HYD-10", "Hydraulic filter 10 micron", "Spin-on return filter", "DLFLTHYD10", 6, 12, 24),
    ("GSK-NBR-40", "NBR gasket 40 mm", "Oil resistant nitrile", "DLGSKNBR40", 15, 30, 60),
    ("CBL-CAT6-5", "Cat6 patch cable 5 m", "Snagless boot, blue", "DLCBLCAT65", 8, 16, 32),
    ("LUB-EP2", "EP2 grease cartridge", "400 g lithium complex", "DLLUBEP2", 10, 18, 36),
    ("SEN-PROX-12", "Proximity sensor 12 mm", "PNP NO, M12 connector", "DLSENPROX12", 4, 8, 16),
    ("PPE-GLV-L", "Cut-resistant gloves L", "ANSI A4, pair", "DLPPEGLVL", 20, 40, 80),
]

LOCATIONS = [
    ("RCV-01", "Receiving dock 1", "RECEIVING", None, None, "receiving"),
    ("RCV-02", "Receiving dock 2", "RECEIVING", None, None, "receiving"),
    ("Q-01", "Quarantine hold", "QUARANTINE", None, None, "quarantine"),
    ("A-01-01", "Aisle A bin 01-01", "STORAGE", "A", "01-01", "storage"),
    ("A-01-02", "Aisle A bin 01-02", "STORAGE", "A", "01-02", "storage"),
    ("A-01-03", "Aisle A bin 01-03", "STORAGE", "A", "01-03", "storage"),
    ("A-02-01", "Aisle A bin 02-01", "STORAGE", "A", "02-01", "storage"),
    ("A-02-02", "Aisle A bin 02-02", "STORAGE", "A", "02-02", "storage"),
    ("B-01-01", "Aisle B bin 01-01", "STORAGE", "B", "01-01", "storage"),
    ("B-01-02", "Aisle B bin 01-02", "STORAGE", "B", "01-02", "storage"),
    ("B-02-01", "Aisle B bin 02-01", "STORAGE", "B", "02-01", "storage"),
    ("P-01-01", "Pick face P-01-01", "PICK", "P", "01-01", "pick"),
    ("P-01-02", "Pick face P-01-02", "PICK", "P", "01-02", "pick"),
    ("SHIP-01", "Shipping lane 1", "SHIPPING", None, None, "shipping"),
]


def catalog_is_empty(db: Session) -> bool:
    return db.scalar(select(func.count()).select_from(Sku)) == 0


def seed_catalog(db: Session) -> None:
    if not catalog_is_empty(db):
        return

    sku_by_code: dict[str, Sku] = {}
    for code, name, description, barcode, min_qty, reorder_qty, target_qty in SKUS:
        sku = Sku(
            sku_code=code,
            name=name,
            description=description,
            unit="ea",
            barcode=barcode,
            active=True,
        )
        db.add(sku)
        db.flush()
        sku_by_code[code] = sku
        db.add(
            ReorderRule(
                sku_id=sku.id,
                min_qty=min_qty,
                reorder_qty=reorder_qty,
                target_qty=target_qty,
                active=True,
            )
        )

    for code, name, zone, aisle, bin_code, location_type in LOCATIONS:
        db.add(
            Location(
                code=code,
                name=name,
                zone=zone,
                aisle=aisle,
                bin=bin_code,
                location_type=location_type,
                active=True,
            )
        )
    db.flush()

    now = datetime.now(timezone.utc)
    inbound = Shipment(
        shipment_number="ASN-1042",
        direction="inbound",
        status="expected",
        partner_name="Helios Bearings",
        expected_at=now + timedelta(hours=6),
        notes="Dock appointment for bearings and filters.",
    )
    inbound_partial = Shipment(
        shipment_number="ASN-1043",
        direction="inbound",
        status="expected",
        partner_name="Midwest Fastener",
        expected_at=now + timedelta(days=1),
        notes="Partial receipt expected across two dock checks.",
    )
    outbound = Shipment(
        shipment_number="SO-2201",
        direction="outbound",
        status="open",
        partner_name="Lakeshore Assembly",
        expected_at=now + timedelta(hours=10),
        notes="Line-side kit for Thursday build.",
    )
    outbound_later = Shipment(
        shipment_number="SO-2204",
        direction="outbound",
        status="open",
        partner_name="Calumet Maintenance",
        expected_at=now + timedelta(days=2),
        notes="MRO replenishment.",
    )
    db.add_all([inbound, inbound_partial, outbound, outbound_later])
    db.flush()

    db.add_all(
        [
            ShipmentLine(shipment_id=inbound.id, sku_id=sku_by_code["BRK-6204"].id, quantity=24),
            ShipmentLine(shipment_id=inbound.id, sku_id=sku_by_code["FLT-HYD-10"].id, quantity=12),
            ShipmentLine(shipment_id=inbound_partial.id, sku_id=sku_by_code["FST-M8-25"].id, quantity=200),
            ShipmentLine(shipment_id=inbound_partial.id, sku_id=sku_by_code["FST-M8-N"].id, quantity=200),
            ShipmentLine(shipment_id=outbound.id, sku_id=sku_by_code["BRK-6204"].id, quantity=6),
            ShipmentLine(shipment_id=outbound.id, sku_id=sku_by_code["GSK-NBR-40"].id, quantity=8),
            ShipmentLine(shipment_id=outbound_later.id, sku_id=sku_by_code["PPE-GLV-L"].id, quantity=10),
            ShipmentLine(shipment_id=outbound_later.id, sku_id=sku_by_code["LUB-EP2"].id, quantity=4),
        ]
    )
    db.flush()


OPENING_STOCK = [
    ("BRK-6204", "RCV-01", "A-01-01", 18, 40),
    ("BRK-6205", "RCV-01", "A-01-02", 22, 38),
    ("FST-M8-25", "RCV-01", "B-01-01", 260, 36),
    ("FST-M8-N", "RCV-01", "B-01-02", 240, 36),
    ("FLT-HYD-10", "RCV-01", "A-02-01", 4, 34),
    ("GSK-NBR-40", "RCV-01", "A-02-02", 28, 32),
    ("CBL-CAT6-5", "RCV-02", "B-02-01", 9, 50),
    ("LUB-EP2", "RCV-02", "A-01-03", 14, 28),
    ("SEN-PROX-12", "RCV-02", "P-01-01", 3, 21),
    ("PPE-GLV-L", "RCV-02", "P-01-02", 36, 18),
]


def _by_code(db: Session) -> tuple[dict[str, Sku], dict[str, Location]]:
    skus = {sku.sku_code: sku for sku in db.scalars(select(Sku))}
    locations = {location.code: location for location in db.scalars(select(Location))}
    return skus, locations


def seed_stock(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(InventoryBalance)):
        return
    if catalog_is_empty(db):
        seed_catalog(db)

    skus, locations = _by_code(db)
    now = datetime.now(timezone.utc)
    for sku_code, dock, bin_code, qty, days_ago in OPENING_STOCK:
        received_at = now - timedelta(days=days_ago)
        inventory.receive(
            db,
            ReceiveCommand(
                sku_id=skus[sku_code].id,
                location_id=locations[dock].id,
                quantity=qty,
                actor="seed",
                notes="Opening receipt",
                occurred_at=received_at,
            ),
        )
        inventory.move(
            db,
            MoveCommand(
                sku_id=skus[sku_code].id,
                from_location_id=locations[dock].id,
                to_location_id=locations[bin_code].id,
                quantity=qty,
                movement_type="PUTAWAY",
                actor="seed",
                notes="Opening putaway",
                occurred_at=received_at + timedelta(hours=2),
            ),
        )

    inventory.pick(
        db,
        PickCommand(
            sku_id=skus["FST-M8-25"].id,
            from_location_id=locations["B-01-01"].id,
            to_location_id=locations["SHIP-01"].id,
            quantity=40,
            actor="seed",
            notes="Historical pick",
            occurred_at=now - timedelta(days=12),
        ),
    )
    inventory.ship(
        db,
        ShipCommand(
            sku_id=skus["FST-M8-25"].id,
            location_id=locations["SHIP-01"].id,
            quantity=40,
            actor="seed",
            notes="Historical shipment",
            occurred_at=now - timedelta(days=12) + timedelta(hours=3),
        ),
    )
    db.flush()
    evaluate_notifications(db)


def seed_warehouse(db: Session) -> None:
    seed_catalog(db)
    seed_stock(db)
