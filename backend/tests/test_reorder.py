from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.reorder import suggested_quantity


def test_suggested_quantity_uses_target_and_reorder_floor() -> None:
    assert suggested_quantity(available=4, min_qty=6, reorder_qty=12, target_qty=24) == 20
    assert suggested_quantity(available=4, min_qty=6, reorder_qty=12, target_qty=None) == 14
    assert suggested_quantity(available=0, min_qty=10, reorder_qty=18, target_qty=12) == 18


def test_low_stock_notification_follows_actual_available_quantity(
    client: TestClient, db: Session, ids: dict[str, int]
) -> None:
    sku_id = ids["sku:FLT-HYD-10"]
    empty = client.get("/api/notifications")
    assert empty.status_code == 200
    assert empty.json() == []

    receive = client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 4, "actor": "tester"},
    )
    assert receive.status_code == 200, receive.text

    notes = [item for item in client.get("/api/notifications").json() if item["sku_code"] == "FLT-HYD-10"]
    assert len(notes) == 1
    assert notes[0]["available_qty"] == 4
    assert notes[0]["threshold_qty"] == 6
    assert notes[0]["severity"] == "warning"
    assert notes[0]["suggested_qty"] == 20

    reorder = client.get("/api/reorder").json()
    row = next(item for item in reorder if item["sku_code"] == "FLT-HYD-10")
    assert row["below_threshold"] is True
    assert row["available_qty"] == 4

    restock = client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 10, "actor": "tester"},
    )
    assert restock.status_code == 200, restock.text
    open_notes = [item for item in client.get("/api/notifications").json() if item["sku_code"] == "FLT-HYD-10"]
    assert open_notes == []
    resolved = client.get("/api/notifications?include_resolved=true").json()
    assert any(item["sku_code"] == "FLT-HYD-10" and item["resolved_at"] for item in resolved)


def test_reservation_can_trigger_low_stock_without_changing_on_hand(
    client: TestClient, ids: dict[str, int]
) -> None:
    sku_id = ids["sku:SEN-PROX-12"]
    client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 5, "actor": "tester"},
    )
    before = [item for item in client.get("/api/notifications").json() if item["sku_code"] == "SEN-PROX-12"]
    assert before == []
    reserved = client.post(
        "/api/commands/reserve",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 2, "actor": "tester"},
    )
    assert reserved.status_code == 200, reserved.text
    notes = [item for item in client.get("/api/notifications").json() if item["sku_code"] == "SEN-PROX-12"]
    assert len(notes) == 1
    assert notes[0]["available_qty"] == 3
