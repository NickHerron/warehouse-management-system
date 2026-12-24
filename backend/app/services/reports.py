from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import InventoryBalance, Location, Sku, StockMovement
from app.serialize import balance_out, movement_out


def on_hand_report(db: Session) -> dict:
    rows = list(
        db.scalars(
            select(InventoryBalance)
            .join(InventoryBalance.sku)
            .join(InventoryBalance.location)
            .options(selectinload(InventoryBalance.sku), selectinload(InventoryBalance.location))
            .order_by(Sku.sku_code, Location.code)
        ).unique()
    )
    lines = [balance_out(row).model_dump(mode="json") for row in rows if row.on_hand or row.reserved]
    totals: dict[str, dict] = {}
    for line in lines:
        bucket = totals.setdefault(
            line["sku_code"],
            {
                "sku_code": line["sku_code"],
                "sku_name": line["sku_name"],
                "unit": line["unit"],
                "on_hand": 0,
                "reserved": 0,
                "available": 0,
            },
        )
        bucket["on_hand"] += line["on_hand"]
        bucket["reserved"] += line["reserved"]
        bucket["available"] += line["available"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "unit_note": "Quantities are whole units in each SKU's unit label.",
        "sku_totals": list(totals.values()),
        "locations": lines,
    }


def movement_history(
    db: Session,
    *,
    sku_id: int | None = None,
    movement_type: str | None = None,
    limit: int = 200,
) -> list[dict]:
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
    return [movement_out(row).model_dump(mode="json") for row in db.scalars(stmt).unique()]


def slow_movers(db: Session, days: int = 30) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    skus = list(db.scalars(select(Sku).where(Sku.active.is_(True)).order_by(Sku.sku_code)))
    report = []
    for sku in skus:
        on_hand = int(
            db.scalar(select(func.coalesce(func.sum(InventoryBalance.on_hand), 0)).where(InventoryBalance.sku_id == sku.id))
            or 0
        )
        if on_hand <= 0:
            continue
        last_outbound = db.scalar(
            select(func.max(StockMovement.occurred_at)).where(
                StockMovement.sku_id == sku.id,
                StockMovement.movement_type.in_(("PICK", "SHIP")),
            )
        )
        if last_outbound is not None and last_outbound >= cutoff:
            continue
        report.append(
            {
                "sku_id": sku.id,
                "sku_code": sku.sku_code,
                "sku_name": sku.name,
                "unit": sku.unit,
                "on_hand": on_hand,
                "last_outbound_at": last_outbound.isoformat() if last_outbound else None,
                "days_without_outbound": None
                if last_outbound is None
                else (datetime.now(timezone.utc) - last_outbound).days,
                "window_days": days,
            }
        )
    return report


def aging_report(db: Session) -> list[dict]:
    now = datetime.now(timezone.utc)
    skus = list(db.scalars(select(Sku).where(Sku.active.is_(True)).order_by(Sku.sku_code)))
    report = []
    for sku in skus:
        on_hand = int(
            db.scalar(select(func.coalesce(func.sum(InventoryBalance.on_hand), 0)).where(InventoryBalance.sku_id == sku.id))
            or 0
        )
        if on_hand <= 0:
            continue
        last_receipt = db.scalar(
            select(func.max(StockMovement.occurred_at)).where(
                StockMovement.sku_id == sku.id,
                StockMovement.movement_type == "RECEIVE",
            )
        )
        age_days = (now - last_receipt).days if last_receipt else None
        report.append(
            {
                "sku_id": sku.id,
                "sku_code": sku.sku_code,
                "sku_name": sku.name,
                "unit": sku.unit,
                "on_hand": on_hand,
                "last_receipt_at": last_receipt.isoformat() if last_receipt else None,
                "age_days": age_days,
            }
        )
    report.sort(key=lambda row: row["age_days"] or 0, reverse=True)
    return report
