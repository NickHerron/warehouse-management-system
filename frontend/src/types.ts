export type Sku = {
  id: number;
  sku_code: string;
  name: string;
  description: string;
  unit: string;
  barcode: string | null;
  active: boolean;
};

export type Location = {
  id: number;
  code: string;
  name: string;
  zone: string;
  aisle: string | null;
  bin: string | null;
  location_type: string;
  active: boolean;
};

export type Balance = {
  sku_id: number;
  sku_code: string;
  sku_name: string;
  unit: string;
  location_id: number;
  location_code: string;
  zone: string;
  location_type: string;
  on_hand: number;
  reserved: number;
  available: number;
  updated_at: string;
};

export type Movement = {
  id: number;
  occurred_at: string;
  movement_type: string;
  sku_id: number;
  sku_code: string;
  from_location_code: string | null;
  to_location_code: string | null;
  quantity: number;
  reason_code: string | null;
  actor: string;
  notes: string;
};

export type ShipmentLine = {
  id: number;
  sku_id: number;
  sku_code: string;
  sku_name: string;
  unit: string;
  quantity: number;
  quantity_processed: number;
  quantity_remaining: number;
};

export type Shipment = {
  id: number;
  shipment_number: string;
  direction: "inbound" | "outbound";
  status: string;
  partner_name: string;
  expected_at: string | null;
  notes: string;
  lines: ShipmentLine[];
};

export type ReorderRow = {
  id: number;
  sku_id: number;
  sku_code: string;
  sku_name: string;
  unit: string;
  min_qty: number;
  reorder_qty: number;
  target_qty: number | null;
  available_qty: number;
  on_hand_qty: number;
  reserved_qty: number;
  below_threshold: boolean;
  suggested_qty: number;
};

export type Notification = {
  id: number;
  sku_code: string;
  sku_name: string;
  severity: string;
  title: string;
  body: string;
  available_qty: number;
  threshold_qty: number;
  suggested_qty: number;
  acknowledged_at: string | null;
  resolved_at: string | null;
};

export type ScanLookup = {
  query: string;
  match_type: "sku" | "barcode" | "location" | "none";
  sku: Sku | null;
  location: Location | null;
  balances: Balance[];
};

export type Reservation = {
  id: number;
  sku_id: number;
  sku_code: string;
  location_id: number;
  location_code: string;
  quantity: number;
  shipment_line_id: number | null;
  status: string;
};

export type Meta = {
  product: string;
  warehouse: string;
  warehouse_code: string;
  timezone: string;
};
