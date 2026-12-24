import { FormEvent, useEffect, useMemo, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api, formatPlantTime } from "./api";
import ScanBar from "./ScanBar";
import type {
  Balance,
  Location,
  Meta,
  Movement,
  Notification,
  ReorderRow,
  Reservation,
  ScanLookup,
  Shipment,
  Sku,
} from "./types";

const NAV = [
  ["/", "Floor"],
  ["/inventory", "Inventory"],
  ["/catalog", "Catalog"],
  ["/locations", "Locations"],
  ["/inbound", "Inbound"],
  ["/outbound", "Outbound"],
  ["/count", "Cycle count"],
  ["/ledger", "Ledger"],
  ["/reorder", "Reorder"],
  ["/reports", "Reports"],
] as const;

function useWarehouse() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [skus, setSkus] = useState<Sku[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);
  const [balances, setBalances] = useState<Balance[]>([]);
  const [movements, setMovements] = useState<Movement[]>([]);
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [reorder, setReorder] = useState<ReorderRow[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  async function refresh() {
    setError("");
    try {
      const [nextMeta, nextSkus, nextLocations, nextBalances, nextMovements, nextShipments, nextReorder, nextNotes, nextReservations] =
        await Promise.all([
          api.meta(),
          api.skus(),
          api.locations(),
          api.inventory(),
          api.movements(),
          api.shipments(),
          api.reorder(),
          api.notifications(),
          api.reservations(),
        ]);
      setMeta(nextMeta);
      setSkus(nextSkus);
      setLocations(nextLocations);
      setBalances(nextBalances);
      setMovements(nextMovements);
      setShipments(nextShipments);
      setReorder(nextReorder);
      setNotifications(nextNotes);
      setReservations(nextReservations);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Warehouse data could not be loaded");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  return {
    meta,
    skus,
    locations,
    balances,
    movements,
    shipments,
    reorder,
    notifications,
    reservations,
    error,
    loading,
    refresh,
  };
}

export default function App() {
  const warehouse = useWarehouse();
  const [scan, setScan] = useState<ScanLookup | null>(null);
  const location = useLocation();
  const title = NAV.find(([path]) => path === location.pathname)?.[1] ?? "Floor";
  const unread = warehouse.notifications.filter((note) => !note.acknowledged_at).length;
  const tz = warehouse.meta?.timezone ?? "America/Chicago";

  return (
    <div className="shell">
      <aside className="rail">
        <div className="brand">
          <strong>DOCKLINE</strong>
          <span>{warehouse.meta?.warehouse ?? "Warehouse floor"}</span>
        </div>
        <nav className="nav">
          {NAV.map(([path, label]) => (
            <NavLink key={path} to={path} end={path === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="muted">Stock changes only through ledger commands. Quantity fields are not editable.</div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div>
            <h1>{title}</h1>
            <div className="meta">
              {warehouse.meta?.warehouse_code ?? "NL-CHI-01"} · times shown in {tz}
            </div>
          </div>
          <div className="row">
            <span className={`pill ${unread ? "warn" : "ok"}`}>{unread} open alerts</span>
            <button className="btn secondary" onClick={() => void warehouse.refresh()}>
              Refresh
            </button>
          </div>
        </header>
        <ScanBar onResult={setScan} />
        <div className="content">
          {warehouse.loading ? <p>Loading warehouse state…</p> : null}
          {warehouse.error ? <p className="error">{warehouse.error}</p> : null}
          {scan ? <ScanResult scan={scan} tz={tz} onClose={() => setScan(null)} /> : null}
          <Routes>
            <Route path="/" element={<Floor warehouse={warehouse} tz={tz} />} />
            <Route path="/inventory" element={<Inventory balances={warehouse.balances} />} />
            <Route path="/catalog" element={<Catalog skus={warehouse.skus} onChanged={warehouse.refresh} />} />
            <Route path="/locations" element={<Locations locations={warehouse.locations} balances={warehouse.balances} onChanged={warehouse.refresh} />} />
            <Route path="/inbound" element={<Inbound warehouse={warehouse} />} />
            <Route path="/outbound" element={<Outbound warehouse={warehouse} />} />
            <Route path="/count" element={<CycleCount warehouse={warehouse} />} />
            <Route path="/ledger" element={<Ledger movements={warehouse.movements} tz={tz} />} />
            <Route path="/reorder" element={<Reorder rows={warehouse.reorder} notes={warehouse.notifications} onChanged={warehouse.refresh} />} />
            <Route path="/reports" element={<Reports tz={tz} />} />
          </Routes>
        </div>
      </div>
    </div>
  );
}

function ScanResult({ scan, tz, onClose }: { scan: ScanLookup; tz: string; onClose: () => void }) {
  return (
    <section className="panel" style={{ marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2>Scan result · {scan.query}</h2>
        <button className="btn secondary" onClick={onClose}>Close</button>
      </div>
      {scan.match_type === "none" ? <p>No SKU, barcode, or location matched that code. Manual entry is still available.</p> : null}
      {scan.sku ? <p>{scan.sku.sku_code} · {scan.sku.name} · barcode {scan.sku.barcode ?? "none"}</p> : null}
      {scan.location ? <p>{scan.location.code} · {scan.location.zone} · {scan.location.location_type}</p> : null}
      <BalanceTable balances={scan.balances.filter((row) => row.on_hand > 0 || row.reserved > 0)} />
      <p className="muted">Lookup time zone {tz}. Use inbound, outbound, or cycle count to move the matched stock.</p>
    </section>
  );
}

function Floor({ warehouse, tz }: { warehouse: ReturnType<typeof useWarehouse>; tz: string }) {
  const low = warehouse.reorder.filter((row) => row.below_threshold);
  const openShipments = warehouse.shipments.filter((shipment) => !["received", "shipped", "cancelled"].includes(shipment.status));
  const onHand = warehouse.balances.reduce((sum, row) => sum + row.on_hand, 0);
  return (
    <div className="stack">
      <div className="grid-3">
        <div className="kpi">On-hand units<b className="num">{onHand}</b></div>
        <div className="kpi">Open shipments<b className="num">{openShipments.length}</b></div>
        <div className="kpi">Below reorder<b className="num">{low.length}</b></div>
      </div>
      <div className="grid-2">
        <section className="panel">
          <h2>Low stock from live balances</h2>
          {warehouse.notifications.length === 0 ? <p className="muted">No SKU is currently at or below its reorder minimum.</p> : null}
          {warehouse.notifications.map((note) => (
            <div key={note.id} className={`notice ${note.severity === "critical" ? "critical" : ""}`}>
              <strong>{note.title}</strong>
              <div>{note.body}</div>
            </div>
          ))}
        </section>
        <section className="panel">
          <h2>Open work</h2>
          {openShipments.length === 0 ? <p className="muted">No open inbound or outbound shipments.</p> : null}
          <table>
            <tbody>
              {openShipments.map((shipment) => (
                <tr key={shipment.id}>
                  <td>{shipment.shipment_number}</td>
                  <td>{shipment.direction}</td>
                  <td>{shipment.partner_name}</td>
                  <td><span className="pill">{shipment.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
      <section className="panel">
        <h2>Latest ledger rows</h2>
        <Ledger movements={warehouse.movements.slice(0, 8)} tz={tz} compact />
      </section>
    </div>
  );
}

function Inventory({ balances }: { balances: Balance[] }) {
  const [query, setQuery] = useState("");
  const rows = balances.filter((row) => (row.on_hand > 0 || row.reserved > 0) && `${row.sku_code} ${row.location_code} ${row.sku_name}`.toLowerCase().includes(query.toLowerCase()));
  return (
    <section className="panel">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2>On-hand by SKU and location</h2>
        <input className="field" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Filter SKU or location" />
      </div>
      {rows.length === 0 ? <p className="muted">No balances match this filter. Receive stock to create the first ledger rows.</p> : <BalanceTable balances={rows} />}
    </section>
  );
}

function BalanceTable({ balances }: { balances: Balance[] }) {
  return (
    <table>
      <thead>
        <tr>
          <th>SKU</th>
          <th>Location</th>
          <th>On hand</th>
          <th>Reserved</th>
          <th>Available</th>
        </tr>
      </thead>
      <tbody>
        {balances.map((row) => (
          <tr key={`${row.sku_id}-${row.location_id}`}>
            <td>{row.sku_code}<div className="muted">{row.sku_name}</div></td>
            <td>{row.location_code}<div className="muted">{row.zone}</div></td>
            <td className="num">{row.on_hand} {row.unit}</td>
            <td className="num">{row.reserved}</td>
            <td className="num">{row.available}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Catalog({ skus, onChanged }: { skus: Sku[]; onChanged: () => Promise<void> }) {
  const [form, setForm] = useState({ sku_code: "", name: "", barcode: "", unit: "ea", description: "" });
  const [message, setMessage] = useState("");
  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      await api.createSku(form);
      setForm({ sku_code: "", name: "", barcode: "", unit: "ea", description: "" });
      await onChanged();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "SKU could not be saved");
    }
  }
  return (
    <div className="grid-2">
      <section className="panel">
        <h2>SKU catalog</h2>
        <table>
          <thead><tr><th>SKU</th><th>Name</th><th>Barcode</th><th>Unit</th></tr></thead>
          <tbody>
            {skus.map((sku) => (
              <tr key={sku.id}><td>{sku.sku_code}</td><td>{sku.name}</td><td>{sku.barcode ?? "—"}</td><td>{sku.unit}</td></tr>
            ))}
          </tbody>
        </table>
      </section>
      <form className="panel stack" onSubmit={onSubmit}>
        <h2>Add SKU</h2>
        <input className="field" required placeholder="SKU code" value={form.sku_code} onChange={(e) => setForm({ ...form, sku_code: e.target.value })} />
        <input className="field" required placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <input className="field" placeholder="Barcode" value={form.barcode} onChange={(e) => setForm({ ...form, barcode: e.target.value })} />
        <input className="field" placeholder="Unit" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} />
        <textarea className="field" placeholder="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
        <button className="btn" type="submit">Save SKU</button>
        {message ? <div className="error">{message}</div> : null}
      </form>
    </div>
  );
}

function Locations({ locations, balances, onChanged }: { locations: Location[]; balances: Balance[]; onChanged: () => Promise<void> }) {
  const [form, setForm] = useState({ code: "", name: "", zone: "STORAGE", aisle: "", bin: "", location_type: "storage" });
  const [message, setMessage] = useState("");
  const occupancy = useMemo(() => {
    const map = new Map<number, number>();
    for (const row of balances) map.set(row.location_id, (map.get(row.location_id) ?? 0) + row.on_hand);
    return map;
  }, [balances]);
  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    try {
      await api.createLocation(form);
      await onChanged();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Location could not be saved");
    }
  }
  return (
    <div className="grid-2">
      <section className="panel">
        <h2>Zone / aisle / bin</h2>
        <table>
          <thead><tr><th>Code</th><th>Zone</th><th>Aisle</th><th>Bin</th><th>On hand</th></tr></thead>
          <tbody>
            {locations.map((location) => (
              <tr key={location.id}>
                <td>{location.code}<div className="muted">{location.name}</div></td>
                <td>{location.zone}</td>
                <td>{location.aisle ?? "—"}</td>
                <td>{location.bin ?? "—"}</td>
                <td className="num">{occupancy.get(location.id) ?? 0}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <form className="panel stack" onSubmit={onSubmit}>
        <h2>Add location</h2>
        <input className="field" required placeholder="Code" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
        <input className="field" required placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <input className="field" required placeholder="Zone" value={form.zone} onChange={(e) => setForm({ ...form, zone: e.target.value })} />
        <input className="field" placeholder="Aisle" value={form.aisle} onChange={(e) => setForm({ ...form, aisle: e.target.value })} />
        <input className="field" placeholder="Bin" value={form.bin} onChange={(e) => setForm({ ...form, bin: e.target.value })} />
        <select value={form.location_type} onChange={(e) => setForm({ ...form, location_type: e.target.value })}>
          <option value="receiving">receiving</option>
          <option value="storage">storage</option>
          <option value="pick">pick</option>
          <option value="shipping">shipping</option>
          <option value="quarantine">quarantine</option>
        </select>
        <button className="btn" type="submit">Save location</button>
        {message ? <div className="error">{message}</div> : null}
      </form>
    </div>
  );
}

function Inbound({ warehouse }: { warehouse: ReturnType<typeof useWarehouse> }) {
  const inbound = warehouse.shipments.filter((shipment) => shipment.direction === "inbound");
  const docks = warehouse.locations.filter((location) => location.location_type === "receiving");
  const dests = warehouse.locations.filter((location) => ["storage", "pick", "quarantine"].includes(location.location_type));
  const [message, setMessage] = useState("");
  async function receive(shipment: Shipment, lineId: number, skuId: number, qty: number, locationId: number) {
    setMessage("");
    try {
      await api.command("receive", { sku_id: skuId, location_id: locationId, quantity: qty, shipment_id: shipment.id, shipment_line_id: lineId });
      await warehouse.refresh();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Receive failed");
    }
  }
  async function putaway(skuId: number, fromId: number, toId: number, qty: number) {
    setMessage("");
    try {
      await api.command("putaway", { sku_id: skuId, from_location_id: fromId, to_location_id: toId, quantity: qty });
      await warehouse.refresh();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Putaway failed");
    }
  }
  const dockStock = warehouse.balances.filter((row) => row.location_type === "receiving" && row.available > 0);
  return (
    <div className="stack">
      {message ? <div className="error">{message}</div> : null}
      <section className="panel">
        <h2>Receive inbound lines onto a dock</h2>
        {inbound.map((shipment) => (
          <div key={shipment.id} style={{ marginBottom: 16 }}>
            <strong>{shipment.shipment_number}</strong> · {shipment.partner_name} · <span className="pill">{shipment.status}</span>
            {shipment.lines.map((line) => (
              <ReceiveLine key={line.id} line={line} docks={docks} disabled={line.quantity_remaining <= 0} onReceive={(qty, loc) => receive(shipment, line.id, line.sku_id, qty, loc)} />
            ))}
          </div>
        ))}
      </section>
      <section className="panel">
        <h2>Putaway from receiving</h2>
        {dockStock.length === 0 ? <p className="muted">No received stock is waiting on a dock.</p> : null}
        {dockStock.map((row) => (
          <PutawayLine key={`${row.sku_id}-${row.location_id}`} row={row} dests={dests} onPutaway={(toId, qty) => putaway(row.sku_id, row.location_id, toId, qty)} />
        ))}
      </section>
    </div>
  );
}

function ReceiveLine({ line, docks, disabled, onReceive }: { line: Shipment["lines"][number]; docks: Location[]; disabled: boolean; onReceive: (qty: number, locationId: number) => void }) {
  const [qty, setQty] = useState(line.quantity_remaining || 1);
  const [locationId, setLocationId] = useState(docks[0]?.id ?? 0);
  return (
    <div className="row" style={{ marginTop: 8 }}>
      <span>{line.sku_code} remaining {line.quantity_remaining} {line.unit}</span>
      <input className="field" type="number" min={1} max={line.quantity_remaining} value={qty} onChange={(e) => setQty(Number(e.target.value))} />
      <select value={locationId} onChange={(e) => setLocationId(Number(e.target.value))}>
        {docks.map((dock) => <option key={dock.id} value={dock.id}>{dock.code}</option>)}
      </select>
      <button className="btn" disabled={disabled} onClick={() => onReceive(qty, locationId)}>Receive</button>
    </div>
  );
}

function PutawayLine({ row, dests, onPutaway }: { row: Balance; dests: Location[]; onPutaway: (toId: number, qty: number) => void }) {
  const [qty, setQty] = useState(row.available);
  const [toId, setToId] = useState(dests[0]?.id ?? 0);
  return (
    <div className="row" style={{ marginBottom: 8 }}>
      <span>{row.sku_code} at {row.location_code} · available {row.available}</span>
      <input className="field" type="number" min={1} max={row.available} value={qty} onChange={(e) => setQty(Number(e.target.value))} />
      <select value={toId} onChange={(e) => setToId(Number(e.target.value))}>
        {dests.map((dest) => <option key={dest.id} value={dest.id}>{dest.code}</option>)}
      </select>
      <button className="btn" onClick={() => onPutaway(toId, qty)}>Putaway</button>
    </div>
  );
}

function Outbound({ warehouse }: { warehouse: ReturnType<typeof useWarehouse> }) {
  const outbound = warehouse.shipments.filter((shipment) => shipment.direction === "outbound");
  const sources = warehouse.balances.filter((row) => row.available > 0 && row.location_type !== "shipping");
  const shipping = warehouse.locations.filter((location) => location.location_type === "shipping");
  const staged = warehouse.balances.filter((row) => row.location_type === "shipping" && row.on_hand > 0);
  const [message, setMessage] = useState("");

  async function run(name: string, payload: Record<string, unknown>) {
    setMessage("");
    try {
      await api.command(name, payload);
      await warehouse.refresh();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Command failed");
    }
  }

  return (
    <div className="stack">
      {message ? <div className="error">{message}</div> : null}
      <section className="panel">
        <h2>Reserve available stock</h2>
        <p className="muted">A reservation holds units so a second pick cannot oversell the same available quantity.</p>
        {outbound.map((shipment) => (
          <div key={shipment.id} style={{ marginBottom: 12 }}>
            <strong>{shipment.shipment_number}</strong> · {shipment.partner_name} · <span className="pill">{shipment.status}</span>
            {shipment.lines.map((line) => (
              <ReserveLine
                key={line.id}
                line={line}
                sources={sources.filter((row) => row.sku_id === line.sku_id)}
                onReserve={(locationId, qty) => run("reserve", { sku_id: line.sku_id, location_id: locationId, quantity: qty, shipment_line_id: line.id })}
              />
            ))}
          </div>
        ))}
      </section>
      <section className="panel">
        <h2>Pick reserved stock to shipping</h2>
        {warehouse.reservations.length === 0 ? <p className="muted">No open reservations.</p> : null}
        {warehouse.reservations.map((reservation) => (
          <div className="row" key={reservation.id} style={{ marginBottom: 8 }}>
            <span>#{reservation.id} {reservation.sku_code} · {reservation.quantity} at {reservation.location_code}</span>
            <button className="btn" onClick={() => run("pick", { sku_id: reservation.sku_id, from_location_id: reservation.location_id, to_location_id: shipping[0]?.id, quantity: reservation.quantity, reservation_id: reservation.id, shipment_line_id: reservation.shipment_line_id })}>Pick</button>
            <button className="btn secondary" onClick={() => run("release", { reservation_id: reservation.id })}>Release</button>
          </div>
        ))}
      </section>
      <section className="panel">
        <h2>Ship from the shipping lane</h2>
        {staged.length === 0 ? <p className="muted">Nothing is staged to ship.</p> : null}
        {staged.map((row) => (
          <ShipLine key={`${row.sku_id}-${row.location_id}`} row={row} shipments={outbound} onShip={(qty, shipmentId, lineId) => run("ship", { sku_id: row.sku_id, location_id: row.location_id, quantity: qty, shipment_id: shipmentId, shipment_line_id: lineId })} />
        ))}
      </section>
    </div>
  );
}

function ReserveLine({ line, sources, onReserve }: { line: Shipment["lines"][number]; sources: Balance[]; onReserve: (locationId: number, qty: number) => void }) {
  const [locationId, setLocationId] = useState(sources[0]?.location_id ?? 0);
  const [qty, setQty] = useState(Math.min(line.quantity_remaining, sources[0]?.available ?? 1) || 1);
  if (line.quantity_remaining <= 0) return <div className="muted">{line.sku_code} already shipped</div>;
  return (
    <div className="row" style={{ marginTop: 8 }}>
      <span>{line.sku_code} remaining {line.quantity_remaining}</span>
      <select value={locationId} onChange={(e) => setLocationId(Number(e.target.value))}>
        {sources.map((row) => <option key={row.location_id} value={row.location_id}>{row.location_code} · avail {row.available}</option>)}
      </select>
      <input className="field" type="number" min={1} value={qty} onChange={(e) => setQty(Number(e.target.value))} />
      <button className="btn" disabled={!locationId} onClick={() => onReserve(locationId, qty)}>Reserve</button>
    </div>
  );
}

function ShipLine({ row, shipments, onShip }: { row: Balance; shipments: Shipment[]; onShip: (qty: number, shipmentId?: number, lineId?: number) => void }) {
  const match = shipments.flatMap((shipment) => shipment.lines.filter((line) => line.sku_id === row.sku_id && line.quantity_remaining > 0).map((line) => ({ shipment, line })))[0];
  const [qty, setQty] = useState(Math.min(row.on_hand, match?.line.quantity_remaining ?? row.on_hand));
  return (
    <div className="row" style={{ marginBottom: 8 }}>
      <span>{row.sku_code} staged {row.on_hand} at {row.location_code}</span>
      <input className="field" type="number" min={1} max={row.on_hand} value={qty} onChange={(e) => setQty(Number(e.target.value))} />
      <button className="btn" onClick={() => onShip(qty, match?.shipment.id, match?.line.id)}>Ship</button>
    </div>
  );
}

function CycleCount({ warehouse }: { warehouse: ReturnType<typeof useWarehouse> }) {
  const [skuId, setSkuId] = useState(warehouse.skus[0]?.id ?? 0);
  const [locationId, setLocationId] = useState(warehouse.locations[0]?.id ?? 0);
  const [counted, setCounted] = useState(0);
  const [reason, setReason] = useState("CYCLE_COUNT");
  const [message, setMessage] = useState("");
  const current = warehouse.balances.find((row) => row.sku_id === skuId && row.location_id === locationId);
  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      await api.command("adjust", { sku_id: skuId, location_id: locationId, counted_qty: counted, reason_code: reason });
      await warehouse.refresh();
      setMessage("Adjustment posted to the ledger.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Count failed");
    }
  }
  return (
    <form className="panel stack" onSubmit={onSubmit}>
      <h2>Cycle count adjustment</h2>
      <p className="muted">The counted quantity replaces on-hand only through an ADJUST ledger row. A reason code is required.</p>
      <select value={skuId} onChange={(e) => setSkuId(Number(e.target.value))}>
        {warehouse.skus.map((sku) => <option key={sku.id} value={sku.id}>{sku.sku_code} · {sku.name}</option>)}
      </select>
      <select value={locationId} onChange={(e) => setLocationId(Number(e.target.value))}>
        {warehouse.locations.map((location) => <option key={location.id} value={location.id}>{location.code}</option>)}
      </select>
      <div>System on-hand: <span className="num">{current?.on_hand ?? 0}</span> · reserved {current?.reserved ?? 0}</div>
      <input className="field" type="number" min={0} value={counted} onChange={(e) => setCounted(Number(e.target.value))} />
      <select value={reason} onChange={(e) => setReason(e.target.value)}>
        <option>CYCLE_COUNT</option>
        <option>DAMAGE</option>
        <option>FOUND</option>
        <option>SHRINK</option>
        <option>DATA_CORRECTION</option>
      </select>
      <button className="btn" type="submit">Post adjustment</button>
      {message ? <div className={message.startsWith("Adjustment") ? "oktext" : "error"}>{message}</div> : null}
    </form>
  );
}

function Ledger({ movements, tz, compact = false }: { movements: Movement[]; tz: string; compact?: boolean }) {
  return (
    <section className={compact ? "" : "panel"}>
      {compact ? null : <h2>Append-only movement history</h2>}
      {movements.length === 0 ? <p className="muted">The ledger is empty.</p> : (
        <table>
          <thead><tr><th>When</th><th>Type</th><th>SKU</th><th>Qty</th><th>From</th><th>To</th><th>Reason</th></tr></thead>
          <tbody>
            {movements.map((row) => (
              <tr key={row.id}>
                <td>{formatPlantTime(row.occurred_at, tz)}</td>
                <td>{row.movement_type}</td>
                <td>{row.sku_code}</td>
                <td className="num">{row.quantity}</td>
                <td>{row.from_location_code ?? "—"}</td>
                <td>{row.to_location_code ?? "—"}</td>
                <td>{row.movement_type === "ADJUST" ? row.notes || row.reason_code : (row.reason_code ?? row.notes ?? "—")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Reorder({ rows, notes, onChanged }: { rows: ReorderRow[]; notes: Notification[]; onChanged: () => Promise<void> }) {
  return (
    <div className="stack">
      <section className="panel">
        <h2>Reorder evaluation</h2>
        <p className="muted">Suggested quantity = max(reorder qty, target − available). Available is on-hand minus reserved.</p>
        <table>
          <thead><tr><th>SKU</th><th>Available</th><th>Min</th><th>Suggested</th><th>Status</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.sku_code}<div className="muted">{row.sku_name}</div></td>
                <td className="num">{row.available_qty} {row.unit}</td>
                <td className="num">{row.min_qty}</td>
                <td className="num">{row.below_threshold ? row.suggested_qty : "—"}</td>
                <td>{row.below_threshold ? <span className="pill warn">reorder</span> : <span className="pill ok">ok</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="panel">
        <h2>In-app notifications</h2>
        {notes.length === 0 ? <p className="muted">No open low-stock notifications.</p> : null}
        {notes.map((note) => (
          <div key={note.id} className={`notice ${note.severity === "critical" ? "critical" : ""}`}>
            <strong>{note.title}</strong>
            <div>{note.body}</div>
            {!note.acknowledged_at ? <button className="btn secondary" onClick={() => api.ackNotification(note.id).then(onChanged)}>Acknowledge</button> : <span className="muted">Acknowledged</span>}
          </div>
        ))}
      </section>
    </div>
  );
}

function Reports({ tz }: { tz: string }) {
  const [onHand, setOnHand] = useState<Array<Record<string, string | number>>>([]);
  const [slow, setSlow] = useState<Array<Record<string, string | number | null>>>([]);
  const [aging, setAging] = useState<Array<Record<string, string | number | null>>>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([api.onHandReport(), api.slowMovers(), api.aging()])
      .then(([hand, movers, ages]) => {
        setOnHand(hand.sku_totals);
        setSlow(movers);
        setAging(ages);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Reports failed"));
  }, []);
  return (
    <div className="stack">
      {error ? <div className="error">{error}</div> : null}
      <section className="panel">
        <h2>On-hand totals</h2>
        <table>
          <thead><tr><th>SKU</th><th>On hand</th><th>Reserved</th><th>Available</th></tr></thead>
          <tbody>
            {onHand.map((row) => (
              <tr key={String(row.sku_code)}><td>{row.sku_code}</td><td className="num">{row.on_hand}</td><td className="num">{row.reserved}</td><td className="num">{row.available}</td></tr>
            ))}
          </tbody>
        </table>
      </section>
      <div className="grid-2">
        <section className="panel">
          <h2>Slow movers · 30 days</h2>
          {slow.length === 0 ? <p className="muted">Every stocked SKU moved outbound in the window.</p> : null}
          <table>
            <tbody>
              {slow.map((row) => (
                <tr key={String(row.sku_code)}><td>{row.sku_code}</td><td className="num">{row.on_hand}</td><td>{row.last_outbound_at ? formatPlantTime(String(row.last_outbound_at), tz) : "never"}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="panel">
          <h2>Aging since last receipt</h2>
          <table>
            <tbody>
              {aging.map((row) => (
                <tr key={String(row.sku_code)}><td>{row.sku_code}</td><td className="num">{row.age_days ?? "—"} days</td><td className="num">{row.on_hand}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}
