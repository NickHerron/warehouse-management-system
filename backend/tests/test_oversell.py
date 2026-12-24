from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import InventoryBalance


def test_second_reservation_cannot_oversell_available_stock(client: TestClient, db: Session, ids: dict[str, int]) -> None:
    sku_id = ids["sku:BRK-6204"]
    location_id = ids["loc:RCV-01"]
    receive = client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": location_id, "quantity": 5, "actor": "tester"},
    )
    assert receive.status_code == 200, receive.text

    first = client.post(
        "/api/commands/reserve",
        json={"sku_id": sku_id, "location_id": location_id, "quantity": 4, "actor": "picker-a"},
    )
    second = client.post(
        "/api/commands/reserve",
        json={"sku_id": sku_id, "location_id": location_id, "quantity": 2, "actor": "picker-b"},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 409
    db.expire_all()
    balance = db.get(InventoryBalance, (sku_id, location_id))
    assert balance is not None
    assert balance.on_hand == 5
    assert balance.reserved == 4
