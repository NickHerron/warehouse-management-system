# Architecture

Dockline is a single-warehouse inventory system. The React console never writes a quantity. It posts commands to FastAPI. FastAPI validates the command, locks the affected balance rows, writes one ledger row, and updates balances in the same PostgreSQL transaction.

```text
Operator console
    |  scan lookup, workflow forms
    v
FastAPI command boundary  -- Pydantic validation, idempotency key
    |
    v
Inventory service
    |-- stock_movements   append-only ledger
    |-- inventory_balances on-hand and reserved
    |-- shipments / reservations
    +-- reorder evaluator -> notifications
```

## Boundaries

- Catalog and location edits change master data only.
- `PATCH /api/inventory` is rejected. On-hand is not a writable field.
- Receive, putaway, move, reserve, release, pick, ship, and adjust are the stock commands.
- Reports read balances and the ledger. They do not keep a second stock figure.

## Concurrency

Balance rows are locked with `SELECT … FOR UPDATE`. A reservation or ship that would exceed available or on-hand quantity fails and leaves the ledger unchanged.

## Local demo limits

The demo has one warehouse and no login. That is intentional for a local portfolio run. It is not a multi-tenant secured deployment.
