from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.scan import decode_image

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_manual_sku_and_barcode_lookup(client: TestClient, ids: dict[str, int]) -> None:
    client.post(
        "/api/commands/receive",
        json={
            "sku_id": ids["sku:BRK-6204"],
            "location_id": ids["loc:RCV-01"],
            "quantity": 5,
            "actor": "tester",
        },
    )
    by_sku = client.get("/api/scan/lookup", params={"code": "brk-6204"})
    by_barcode = client.get("/api/scan/lookup", params={"code": "DLBRK6204"})
    assert by_sku.status_code == 200
    assert by_barcode.status_code == 200
    assert by_sku.json()["match_type"] == "sku"
    assert by_barcode.json()["match_type"] == "barcode"
    assert by_sku.json()["sku"]["sku_code"] == "BRK-6204"
    assert by_barcode.json()["balances"][0]["on_hand"] == 5


def test_location_lookup_and_unknown_code(client: TestClient) -> None:
    location = client.get("/api/scan/lookup", params={"code": "A-01-01"})
    missing = client.get("/api/scan/lookup", params={"code": "NO-SUCH-CODE"})
    assert location.status_code == 200
    assert location.json()["match_type"] == "location"
    assert location.json()["location"]["code"] == "A-01-01"
    assert missing.status_code == 200
    assert missing.json()["match_type"] == "none"


def test_known_qr_fixture_decodes_and_looks_up(client: TestClient, db: Session) -> None:
    fixture = FIXTURES / "brk-6204-qr.png"
    assert fixture.exists(), "scan fixture is missing; run scripts/generate-scan-fixtures.py"
    payload = fixture.read_bytes()
    assert decode_image(payload, "image/png") == "DLBRK6204"

    with fixture.open("rb") as handle:
        response = client.post("/api/scan/decode", files={"file": ("brk-6204-qr.png", handle, "image/png")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["match_type"] == "barcode"
    assert body["sku"]["sku_code"] == "BRK-6204"


def test_scan_image_rejects_wrong_type_and_oversize(client: TestClient) -> None:
    bad_type = client.post("/api/scan/decode", files={"file": ("notes.txt", b"not-an-image", "text/plain")})
    assert bad_type.status_code == 400
    huge = client.post(
        "/api/scan/decode",
        files={"file": ("big.png", b"x" * (2 * 1024 * 1024 + 1), "image/png")},
    )
    assert huge.status_code == 400
