#!/usr/bin/env python3
"""Write known QR fixtures used by scan tests and the README."""

from pathlib import Path

import qrcode

ROOT = Path(__file__).resolve().parents[1]
TARGETS = [
    ROOT / "backend" / "fixtures",
    ROOT / "frontend" / "public" / "fixtures",
]
PAYLOADS = {
    "brk-6204-qr.png": "DLBRK6204",
    "a-01-01-qr.png": "A-01-01",
    "sku-brk-6204-qr.png": "BRK-6204",
}


def main() -> None:
    for folder in TARGETS:
        folder.mkdir(parents=True, exist_ok=True)
        for name, payload in PAYLOADS.items():
            image = qrcode.make(payload, border=4)
            image.convert("RGB").save(folder / name)
            print(f"wrote {folder / name} -> {payload}")


if __name__ == "__main__":
    main()
