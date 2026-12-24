-- Dockline warehouse schema. Applied conceptually by SQLAlchemy create_all
-- plus the append-only ledger trigger in app.db.apply_ledger_guard.
-- This file is the readable contract for reviewers.

CREATE TABLE skus (
    id SERIAL PRIMARY KEY,
    sku_code VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(200) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    unit VARCHAR(16) NOT NULL DEFAULT 'ea',
    barcode VARCHAR(64) UNIQUE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE locations (
    id SERIAL PRIMARY KEY,
    code VARCHAR(32) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    zone VARCHAR(32) NOT NULL,
    aisle VARCHAR(16),
    bin VARCHAR(16),
    location_type VARCHAR(32) NOT NULL
        CHECK (location_type IN ('receiving', 'storage', 'pick', 'shipping', 'quarantine')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE inventory_balances (
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    location_id INTEGER NOT NULL REFERENCES locations(id),
    on_hand INTEGER NOT NULL DEFAULT 0 CHECK (on_hand >= 0),
    reserved INTEGER NOT NULL DEFAULT 0 CHECK (reserved >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (sku_id, location_id),
    CHECK (reserved <= on_hand)
);

CREATE TABLE stock_movements (
    id SERIAL PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    movement_type VARCHAR(16) NOT NULL
        CHECK (movement_type IN ('RECEIVE', 'PUTAWAY', 'MOVE', 'RESERVE', 'RELEASE', 'PICK', 'SHIP', 'ADJUST')),
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    from_location_id INTEGER REFERENCES locations(id),
    to_location_id INTEGER REFERENCES locations(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    reason_code VARCHAR(32),
    reference_type VARCHAR(32),
    reference_id INTEGER,
    idempotency_key VARCHAR(80) UNIQUE,
    actor VARCHAR(80) NOT NULL DEFAULT 'operator',
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE shipments (
    id SERIAL PRIMARY KEY,
    shipment_number VARCHAR(32) NOT NULL UNIQUE,
    direction VARCHAR(16) NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    status VARCHAR(16) NOT NULL,
    partner_name VARCHAR(160) NOT NULL,
    expected_at TIMESTAMPTZ,
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE shipment_lines (
    id SERIAL PRIMARY KEY,
    shipment_id INTEGER NOT NULL REFERENCES shipments(id),
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    quantity_processed INTEGER NOT NULL DEFAULT 0 CHECK (quantity_processed >= 0),
    UNIQUE (shipment_id, sku_id)
);

CREATE TABLE reservations (
    id SERIAL PRIMARY KEY,
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    location_id INTEGER NOT NULL REFERENCES locations(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    shipment_line_id INTEGER REFERENCES shipment_lines(id),
    status VARCHAR(16) NOT NULL CHECK (status IN ('open', 'consumed', 'released')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE reorder_rules (
    id SERIAL PRIMARY KEY,
    sku_id INTEGER NOT NULL UNIQUE REFERENCES skus(id),
    min_qty INTEGER NOT NULL CHECK (min_qty >= 0),
    reorder_qty INTEGER NOT NULL CHECK (reorder_qty > 0),
    target_qty INTEGER CHECK (target_qty IS NULL OR target_qty >= min_qty),
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE notifications (
    id SERIAL PRIMARY KEY,
    kind VARCHAR(32) NOT NULL,
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    severity VARCHAR(16) NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
    title VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    available_qty INTEGER NOT NULL,
    threshold_qty INTEGER NOT NULL,
    suggested_qty INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    acknowledged_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ
);

CREATE TABLE cycle_counts (
    id SERIAL PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(id),
    sku_id INTEGER NOT NULL REFERENCES skus(id),
    system_qty INTEGER NOT NULL,
    counted_qty INTEGER NOT NULL CHECK (counted_qty >= 0),
    reason_code VARCHAR(32) NOT NULL,
    movement_id INTEGER REFERENCES stock_movements(id),
    actor VARCHAR(80) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE idempotency_records (
    key VARCHAR(80) PRIMARY KEY,
    command VARCHAR(32) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE OR REPLACE FUNCTION reject_ledger_mutation()
RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'stock_movements is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER stock_movements_no_update
BEFORE UPDATE OR DELETE ON stock_movements
FOR EACH ROW EXECUTE FUNCTION reject_ledger_mutation();
