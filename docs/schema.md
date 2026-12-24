# Schema

Dockline stores warehouse state in PostgreSQL. On-hand quantity is a balance row that changes only in the same transaction as an append-only ledger write.

Times are stored in UTC. The operator interface displays `America/Chicago`.

Quantities are whole units. Each SKU carries its own unit label, usually `ea`.

## Tables

### `skus`

Product catalog. `sku_code` and `barcode` are unique. Catalog edits never change stock.

| Column | Notes |
| --- | --- |
| id | Surrogate key |
| sku_code | Operator-facing SKU, unique |
| name | Product name |
| description | Free text |
| unit | Unit label, for example `ea` |
| barcode | Scan payload, unique when present |
| active | Inactive SKUs cannot move |
| created_at / updated_at | UTC |

### `locations`

One warehouse, hierarchical codes.

| Column | Notes |
| --- | --- |
| code | Unique location code such as `A-01-03` |
| zone | `RECEIVING`, `STORAGE`, `PICK`, `SHIPPING`, `QUARANTINE` |
| aisle | Optional aisle within the zone |
| bin | Optional bin within the aisle |
| location_type | `receiving`, `storage`, `pick`, `shipping`, `quarantine` |
| active | Inactive locations reject movements |

### `inventory_balances`

Current on-hand and reserved quantity for one SKU at one location.

- Primary key `(sku_id, location_id)`
- `on_hand >= 0`
- `reserved >= 0`
- `reserved <= on_hand`
- Available quantity is `on_hand - reserved`

There is no API that writes these columns directly.

### `stock_movements`

Append-only ledger. A database trigger rejects `UPDATE` and `DELETE`.

| Column | Notes |
| --- | --- |
| movement_type | `RECEIVE`, `PUTAWAY`, `MOVE`, `RESERVE`, `RELEASE`, `PICK`, `SHIP`, `ADJUST` |
| quantity | Positive unit count |
| from_location_id / to_location_id | Direction of the movement |
| reason_code | Required for `ADJUST` |
| idempotency_key | Unique when the client supplies one |
| occurred_at | UTC event time |
| actor | Operator label for the local demo |

### `shipments` and `shipment_lines`

Inbound and outbound documents. Line quantities are expected units. `quantity_processed` records how many units have been received or shipped against that line.

Inbound statuses: `expected`, `receiving`, `received`, `cancelled`.

Outbound statuses: `open`, `allocated`, `picked`, `shipping`, `shipped`, `cancelled`.

### `reservations`

Open reservations hold units so two picks cannot allocate the same available stock. Status is `open`, `consumed`, or `released`.

### `reorder_rules`

One rule per SKU: `min_qty`, `reorder_qty`, optional `target_qty`.

### `notifications`

Low-stock notices written by the reorder evaluator from current available stock. They are not static badges.

### `cycle_counts`

Record of a counted quantity, the system quantity at count time, the reason code, and the adjustment movement.

### `idempotency_records`

Stores the first successful response for a client idempotency key so a repeated submit returns that response and does not apply the command again.

## Invariants

1. Every on-hand change has a matching ledger row in the same transaction.
2. On-hand never goes negative.
3. Reserved quantity never exceeds on-hand.
4. A repeated command with the same idempotency key and the same payload returns the original result.
5. Ledger rows are never edited or deleted.
