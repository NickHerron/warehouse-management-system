from io import BytesIO

from PIL import Image
from pyzbar.pyzbar import decode
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.models import Location, Sku
from app.schemas import LocationOut, ScanLookupOut, SkuOut
from app.serialize import balance_out, load_balances

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024


def lookup(db: Session, raw_code: str) -> ScanLookupOut:
    query = raw_code.strip()
    if not query:
        raise DomainError("Scan code must not be blank")
    normalized = query.upper()

    sku = db.scalar(select(Sku).where(func.upper(Sku.sku_code) == normalized))
    match_type = "sku" if sku else None
    if sku is None:
        sku = db.scalar(select(Sku).where(func.upper(Sku.barcode) == normalized))
        match_type = "barcode" if sku else None
    if sku is not None:
        balances = [balance_out(row) for row in load_balances(db, sku_id=sku.id)]
        return ScanLookupOut(
            query=query,
            match_type=match_type,  # type: ignore[arg-type]
            sku=SkuOut.model_validate(sku),
            balances=balances,
        )

    location = db.scalar(select(Location).where(func.upper(Location.code) == normalized))
    if location is not None:
        balances = [balance_out(row) for row in load_balances(db, location_id=location.id)]
        return ScanLookupOut(
            query=query,
            match_type="location",
            location=LocationOut.model_validate(location),
            balances=balances,
        )

    return ScanLookupOut(query=query, match_type="none")


def decode_image(payload: bytes, content_type: str | None) -> str:
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise DomainError("Scan image must be PNG, JPEG, or WebP")
    if len(payload) > MAX_IMAGE_BYTES:
        raise DomainError("Scan image exceeds the 2 MB limit")
    if not payload:
        raise DomainError("Scan image is empty")
    try:
        image = Image.open(BytesIO(payload))
        image.load()
        image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise DomainError("Scan image could not be read") from exc

    decoded = decode(image)
    if not decoded:
        raise DomainError("No barcode or QR code was found in the image")
    text = decoded[0].data.decode("utf-8").strip()
    if not text:
        raise DomainError("Decoded scan payload was empty")
    return text
