from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import InventoryBalance, StockMovement


def _balance(db: Session, sku_id: int, location_id: int) -> InventoryBalance | None:
    db.expire_all()
    return db.get(InventoryBalance, (sku_id, location_id))


def test_receive_increases_stock(client: TestClient, db: Session, ids: dict[str, int]) -> None:
    sku_id = ids["sku:BRK-6204"]
    location_id = ids["loc:RCV-01"]
    response = client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": location_id, "quantity": 10, "actor": "tester"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["movement"]["movement_type"] == "RECEIVE"
    assert body["replayed"] is False
    balance = _balance(db, sku_id, location_id)
    assert balance is not None
    assert balance.on_hand == 10
    movements = db.query(StockMovement).filter(StockMovement.sku_id == sku_id).all()
    assert len(movements) == 1
    assert movements[0].quantity == 10


def test_ship_decreases_stock(client: TestClient, db: Session, ids: dict[str, int]) -> None:
    sku_id = ids["sku:GSK-NBR-40"]
    receive = client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 8, "actor": "tester"},
    )
    assert receive.status_code == 200, receive.text
    pick = client.post(
        "/api/commands/pick",
        json={
            "sku_id": sku_id,
            "from_location_id": ids["loc:RCV-01"],
            "to_location_id": ids["loc:SHIP-01"],
            "quantity": 8,
            "actor": "tester",
        },
    )
    assert pick.status_code == 200, pick.text
    ship = client.post(
        "/api/commands/ship",
        json={"sku_id": sku_id, "location_id": ids["loc:SHIP-01"], "quantity": 5, "actor": "tester"},
    )
    assert ship.status_code == 200, ship.text
    shipping = _balance(db, sku_id, ids["loc:SHIP-01"])
    assert shipping is not None
    assert shipping.on_hand == 3


def test_ship_beyond_on_hand_fails(client: TestClient, db: Session, ids: dict[str, int]) -> None:
    sku_id = ids["sku:LUB-EP2"]
    client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 2, "actor": "tester"},
    )
    client.post(
        "/api/commands/pick",
        json={
            "sku_id": sku_id,
            "from_location_id": ids["loc:RCV-01"],
            "to_location_id": ids["loc:SHIP-01"],
            "quantity": 2,
            "actor": "tester",
        },
    )
    response = client.post(
        "/api/commands/ship",
        json={"sku_id": sku_id, "location_id": ids["loc:SHIP-01"], "quantity": 3, "actor": "tester"},
    )
    assert response.status_code == 409
    shipping = _balance(db, sku_id, ids["loc:SHIP-01"])
    assert shipping is not None
    assert shipping.on_hand == 2
    ship_rows = db.query(StockMovement).filter(StockMovement.movement_type == "SHIP").all()
    assert ship_rows == []


def test_repeated_submit_with_idempotency_key_does_not_double_apply(
    client: TestClient, db: Session, ids: dict[str, int]
) -> None:
    sku_id = ids["sku:BRK-6205"]
    location_id = ids["loc:RCV-02"]
    payload = {"sku_id": sku_id, "location_id": location_id, "quantity": 7, "actor": "tester"}
    headers = {"Idempotency-Key": "recv-brk-6205-once"}
    first = client.post("/api/commands/receive", json=payload, headers=headers)
    second = client.post("/api/commands/receive", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["replayed"] is False
    assert second.json()["replayed"] is True
    assert first.json()["movement"]["id"] == second.json()["movement"]["id"]
    balance = _balance(db, sku_id, location_id)
    assert balance is not None
    assert balance.on_hand == 7
    assert db.query(StockMovement).filter(StockMovement.sku_id == sku_id).count() == 1


def test_invalid_location_is_rejected(client: TestClient, ids: dict[str, int]) -> None:
    response = client.post(
        "/api/commands/receive",
        json={"sku_id": ids["sku:BRK-6204"], "location_id": 999999, "quantity": 1, "actor": "tester"},
    )
    assert response.status_code in {400, 404}
    detail = response.json()["detail"]
    message = detail["message"] if isinstance(detail, dict) else str(detail)
    assert "location" in message.lower()


def test_direct_quantity_edit_is_rejected(client: TestClient) -> None:
    response = client.patch("/api/inventory", json={"on_hand": 99})
    assert response.status_code == 405


def test_adjust_requires_reason_and_writes_ledger(client: TestClient, db: Session, ids: dict[str, int]) -> None:
    sku_id = ids["sku:PPE-GLV-L"]
    location_id = ids["loc:RCV-01"]
    client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": location_id, "quantity": 6, "actor": "tester"},
    )
    missing_reason = client.post(
        "/api/commands/adjust",
        json={"sku_id": sku_id, "location_id": location_id, "counted_qty": 4, "actor": "tester"},
    )
    assert missing_reason.status_code == 422
    adjusted = client.post(
        "/api/commands/adjust",
        json={
            "sku_id": sku_id,
            "location_id": location_id,
            "counted_qty": 4,
            "reason_code": "CYCLE_COUNT",
            "actor": "tester",
        },
    )
    assert adjusted.status_code == 200, adjusted.text
    balance = _balance(db, sku_id, location_id)
    assert balance is not None
    assert balance.on_hand == 4
    movement = db.query(StockMovement).filter(StockMovement.movement_type == "ADJUST").one()
    assert movement.reason_code == "CYCLE_COUNT"
