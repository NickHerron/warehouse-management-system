# Inventory rules

On-hand quantity is never typed into a balance field. Each change is a command.

## Commands

| Command | Effect |
| --- | --- |
| Receive | Adds units to a receiving location. Optional inbound shipment line cannot be over-received. |
| Putaway | Moves available units from receiving to storage, pick, or quarantine. |
| Move | Moves available units between two active locations. Reserved units stay put. |
| Reserve | Increases reserved quantity when available quantity covers the request. |
| Release | Returns an open reservation to available stock. |
| Pick | Moves units to a shipping location. An open reservation is consumed. |
| Ship | Removes units from a shipping location. Fails when on-hand is too low. |
| Adjust | Cycle count. Requires a reason code. Counted quantity cannot fall below reserved quantity. |

## Availability

`available = on_hand - reserved`

A pick or reservation that would make available negative is rejected. Two open reservations cannot allocate the same units.

## Idempotency

Stock-changing endpoints accept an `Idempotency-Key` header. The first successful request stores its response. A later request with the same key and the same payload returns that stored response and sets `replayed` to true. The same key with a different payload is rejected.

## Ledger

`stock_movements` is append-only. PostgreSQL rejects updates and deletes.
