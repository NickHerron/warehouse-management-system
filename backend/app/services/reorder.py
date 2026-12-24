"""Reorder evaluation from live available stock.

available = sum(on_hand - reserved) for the SKU
suggested = max(reorder_qty, target - available)
where target is target_qty, or min_qty + reorder_qty when target_qty is unset.
"""

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import InventoryBalance, Notification, ReorderRule, Sku
from app.schemas import ReorderRuleOut


def sku_totals(db: Session, sku_id: int) -> tuple[int, int, int]:
    row = db.execute(
        select(
            func.coalesce(func.sum(InventoryBalance.on_hand), 0),
            func.coalesce(func.sum(InventoryBalance.reserved), 0),
        ).where(InventoryBalance.sku_id == sku_id)
    ).one()
    on_hand = int(row[0])
    reserved = int(row[1])
    return on_hand, reserved, on_hand - reserved


def suggested_quantity(available: int, min_qty: int, reorder_qty: int, target_qty: int | None) -> int:
    target = target_qty if target_qty is not None else min_qty + reorder_qty
    return max(reorder_qty, target - available)


def evaluate_rule(db: Session, rule: ReorderRule) -> ReorderRuleOut:
    sku = db.get(Sku, rule.sku_id)
    assert sku is not None
    on_hand, reserved, available = sku_totals(db, rule.sku_id)
    below = bool(rule.active and available <= rule.min_qty)
    suggested = suggested_quantity(available, rule.min_qty, rule.reorder_qty, rule.target_qty) if below else 0
    return ReorderRuleOut(
        id=rule.id,
        sku_id=rule.sku_id,
        sku_code=sku.sku_code,
        sku_name=sku.name,
        unit=sku.unit,
        min_qty=rule.min_qty,
        reorder_qty=rule.reorder_qty,
        target_qty=rule.target_qty,
        active=rule.active,
        available_qty=available,
        on_hand_qty=on_hand,
        reserved_qty=reserved,
        below_threshold=below,
        suggested_qty=suggested,
    )


def list_reorder(db: Session) -> list[ReorderRuleOut]:
    rules = list(db.scalars(select(ReorderRule).order_by(ReorderRule.id)))
    return [evaluate_rule(db, rule) for rule in rules]


def _open_notification(db: Session, sku_id: int) -> Notification | None:
    return db.scalar(
        select(Notification)
        .where(
            Notification.sku_id == sku_id,
            Notification.kind == "LOW_STOCK",
            Notification.resolved_at.is_(None),
        )
        .order_by(Notification.id.desc())
    )


def evaluate_notifications(db: Session) -> list[Notification]:
    now = datetime.now(timezone.utc)
    changed: list[Notification] = []
    for rule in db.scalars(select(ReorderRule)):
        snapshot = evaluate_rule(db, rule)
        open_note = _open_notification(db, rule.sku_id)
        if snapshot.below_threshold:
            severity = "critical" if snapshot.available_qty == 0 else "warning"
            title = f"{snapshot.sku_code} is below reorder threshold"
            body = (
                f"Available {snapshot.available_qty} {snapshot.unit} is at or below "
                f"minimum {snapshot.min_qty} {snapshot.unit}. "
                f"Suggested replenishment is {snapshot.suggested_qty} {snapshot.unit}."
            )
            if open_note is None:
                open_note = Notification(
                    kind="LOW_STOCK",
                    sku_id=rule.sku_id,
                    severity=severity,
                    title=title,
                    body=body,
                    available_qty=snapshot.available_qty,
                    threshold_qty=rule.min_qty,
                    suggested_qty=snapshot.suggested_qty,
                )
                db.add(open_note)
            else:
                open_note.severity = severity
                open_note.title = title
                open_note.body = body
                open_note.available_qty = snapshot.available_qty
                open_note.threshold_qty = rule.min_qty
                open_note.suggested_qty = snapshot.suggested_qty
            changed.append(open_note)
        elif open_note is not None:
            open_note.resolved_at = now
            open_note.available_qty = snapshot.available_qty
            changed.append(open_note)
    db.flush()
    return changed


def list_notifications(db: Session, include_resolved: bool = False) -> list[Notification]:
    stmt = select(Notification).order_by(Notification.created_at.desc(), Notification.id.desc())
    if not include_resolved:
        stmt = stmt.where(Notification.resolved_at.is_(None))
    return list(db.scalars(stmt))
