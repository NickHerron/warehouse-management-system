from fastapi.testclient import TestClient


def test_on_hand_report_matches_ledger_after_receive_and_ship(client: TestClient, ids: dict[str, int]) -> None:
    sku_id = ids["sku:CBL-CAT6-5"]
    client.post(
        "/api/commands/receive",
        json={"sku_id": sku_id, "location_id": ids["loc:RCV-01"], "quantity": 9, "actor": "tester"},
    )
    client.post(
        "/api/commands/pick",
        json={
            "sku_id": sku_id,
            "from_location_id": ids["loc:RCV-01"],
            "to_location_id": ids["loc:SHIP-01"],
            "quantity": 4,
            "actor": "tester",
        },
    )
    client.post(
        "/api/commands/ship",
        json={"sku_id": sku_id, "location_id": ids["loc:SHIP-01"], "quantity": 4, "actor": "tester"},
    )

    report = client.get("/api/reports/on-hand").json()
    total = next(item for item in report["sku_totals"] if item["sku_code"] == "CBL-CAT6-5")
    assert total["on_hand"] == 5
    history = client.get("/api/reports/movements", params={"sku_id": sku_id}).json()
    assert [row["movement_type"] for row in history] == ["SHIP", "PICK", "RECEIVE"]
    inventory = client.get("/api/inventory", params={"sku_id": sku_id}).json()
    assert sum(row["on_hand"] for row in inventory) == 5


def test_aging_and_slow_mover_reports_use_movement_dates(client: TestClient, ids: dict[str, int]) -> None:
    sku_id = ids["sku:PPE-GLV-L"]
    client.post(
        "/api/commands/receive",
        json={
            "sku_id": sku_id,
            "location_id": ids["loc:RCV-02"],
            "quantity": 12,
            "actor": "tester",
            "occurred_at": "2026-10-01T12:00:00Z",
        },
    )
    aging = client.get("/api/reports/aging").json()
    row = next(item for item in aging if item["sku_code"] == "PPE-GLV-L")
    assert row["on_hand"] == 12
    assert row["age_days"] is not None and row["age_days"] >= 30

    slow = client.get("/api/reports/slow-movers", params={"days": 30}).json()
    assert any(item["sku_code"] == "PPE-GLV-L" for item in slow)
