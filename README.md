# Dockline Warehouse Management System

Dockline is a local warehouse inventory and logistics application. On-hand stock is the result of validated movements. The console never edits a quantity field in place.

This is Project 2 of Nicholas Herron's engineering portfolio. It is a single-warehouse demo, not a multi-site ERP and not a secured production deployment.

## Problem

A warehouse that stores only a current quantity cannot explain how that quantity changed. Silent edits hide oversells, missed receipts, and cycle-count differences. Dockline keeps an append-only ledger and derives every balance from commands that either commit completely or fail without changing stock.

## What it does

- Product and SKU catalog, including barcode values
- Location hierarchy: zone, aisle, and bin
- Inventory by SKU and location, with on-hand, reserved, and available quantities
- Inbound and outbound shipments with line quantities
- Receive, putaway, reserve, pick, ship, move, and cycle-count adjustment
- Append-only stock movement ledger
- Reorder thresholds and suggested replenishment
- In-app low-stock notifications driven by current available stock
- On-hand, movement, aging, and slow-mover reports
- Scan lookup by camera or image where the browser and decoder allow it, keyboard-wedge input, and manual SKU entry that always works

## Stack

- Frontend: TypeScript, React, Vite
- Backend: Python, FastAPI, Pydantic
- Database: PostgreSQL 16
- Scan decode: browser camera or image upload, plus server-side decode for uploaded images

PostgreSQL is required. Inventory commands use transactions, row locks, and check constraints. SQLite is not used.

No paid service is required.

## Install

Requirements: Python 3.12, Node.js 20+, PostgreSQL 16.

```bash
# Database. Creates local role wms / password wms and databases warehouse and warehouse_test.
./scripts/setup-db.sh

# Backend
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt

# Frontend
cd frontend && npm install && cd ..
```

Copy `.env.example` to `.env` only if you need to override the local defaults. The demo credentials are for a developer machine.

If you prefer Docker for the database only:

```bash
docker compose up -d db
```

Then create the test database if it does not exist:

```bash
PGPASSWORD=wms psql -h 127.0.0.1 -U wms -d warehouse -c 'CREATE DATABASE warehouse_test;'
```

## Run

```bash
./scripts/dev.sh
```

Or start the two processes yourself:

```bash
backend/.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```

- Console: http://127.0.0.1:5173
- API docs: http://127.0.0.1:8000/docs

On first start the API creates the schema, installs the append-only ledger trigger, and seeds Northline Components DC. Opening stock is posted through receive and putaway commands, so the ledger and the balances start in agreement.

To rebuild scan fixtures:

```bash
backend/.venv/bin/python scripts/generate-scan-fixtures.py
```

## Use

1. Open the floor view. Low-stock notices come from live available quantity, not from a hardcoded badge.
2. Scan or type a code in the top field. A USB wedge scanner that types into the focused field and sends Enter works the same way as manual entry.
3. Known fixture codes: `BRK-6204`, barcode `DLBRK6204`, location `A-01-01`. Sample QR images are in `frontend/public/fixtures/`.
4. Inbound: receive a shipment line onto `RCV-01` or `RCV-02`, then put away to a storage, pick, or quarantine bin.
5. Outbound: reserve available stock, pick the reservation to `SHIP-01`, then ship. A second reservation cannot take units that are already reserved.
6. Cycle count: enter the counted quantity and a reason code. The adjustment writes an `ADJUST` ledger row.
7. Reports show on-hand totals, aging since last receipt, and SKUs with no outbound movement in 30 days.

Times are stored in UTC and displayed in `America/Chicago`.

## Inventory rules

See [docs/inventory-rules.md](docs/inventory-rules.md) and [docs/reorder.md](docs/reorder.md).

- `available = on_hand - reserved`
- Receive increases stock at a receiving location
- Ship decreases stock at a shipping location and fails when on-hand is too low
- Repeated submits with the same `Idempotency-Key` and the same payload return the original result
- Invalid or inactive locations are rejected
- Direct `PATCH /api/inventory` returns 405

## Architecture

See [docs/architecture.md](docs/architecture.md) and [docs/schema.md](docs/schema.md).

```text
UI workflows -> FastAPI commands -> inventory service
                                      |-- movement ledger
                                      |-- on-hand balances
                                      |-- shipment state
                                      +-- reorder evaluator
PostgreSQL transactions wrap each stock-changing command.
```

## Tests

```bash
cd backend
.venv/bin/pytest -q
```

The suite covers:

- receive increasing stock
- ship decreasing stock
- shipping beyond on-hand failing
- repeated submit with an idempotency key not double-applying
- a second reservation being unable to oversell available stock
- invalid location rejection
- rejected direct quantity edits
- reorder notifications following actual available stock
- scan lookup by SKU, barcode, location, and a known QR fixture
- report totals matching the ledger after receive and ship

## Screenshots

These images are from the running local console after a clean seed:

- [Floor](screenshots/floor.png)
- [Scan lookup](screenshots/scan-lookup.png)
- [Inventory](screenshots/inventory.png)
- [Inbound](screenshots/inbound.png)
- [Outbound](screenshots/outbound.png)
- [Ledger](screenshots/ledger.png)
- [Reorder](screenshots/reorder.png)
- [Reports](screenshots/reports.png)
- [Narrow floor layout](screenshots/floor-narrow.png)

## Limitations

- One warehouse, one local operator label, no authentication
- Camera scanning depends on the browser, device, and permission prompt. Manual entry and keyboard-wedge input remain available when the camera is blocked
- Image decode accepts PNG, JPEG, and WebP up to 2 MB
- No purchasing, accounting, wave planning, or carrier integration
- Suggested replenishment is a threshold calculation, not a demand forecast
- The demo seed is fictional warehouse data

## License

MIT. See [LICENSE](LICENSE).
