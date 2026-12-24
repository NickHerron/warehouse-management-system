# Reorder evaluation

Available quantity is warehouse-wide:

```text
available = sum(on_hand - reserved) across locations
```

A SKU is below threshold when its reorder rule is active and `available <= min_qty`.

Suggested replenishment:

```text
target = target_qty if set, otherwise min_qty + reorder_qty
suggested = max(reorder_qty, target - available)
```

Severity is `critical` when available quantity is zero, otherwise `warning`.

After every successful stock command the evaluator opens, updates, or resolves a `LOW_STOCK` notification from the current available quantity. The notification list is not a static badge set.
