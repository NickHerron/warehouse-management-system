# Reports

All report figures come from balances and the movement ledger.

- **On-hand** lists SKU totals and location balances. Available quantity is `on_hand - reserved`.
- **Movement history** is the append-only ledger, newest first.
- **Aging** is days since the latest `RECEIVE` for SKUs that still have on-hand stock.
- **Slow movers** are SKUs with on-hand stock and no `PICK` or `SHIP` inside the selected window. The default window is 30 days.

History and on-hand must reconcile: summing location on-hand for a SKU equals the SKU total after every successful command.
