async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (body.detail?.message) message = body.detail.message;
    } catch {
      /* keep status text */
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  meta: () => request<import("./types").Meta>("/api/meta"),
  skus: () => request<import("./types").Sku[]>("/api/skus"),
  createSku: (payload: Record<string, unknown>) =>
    request("/api/skus", { method: "POST", body: JSON.stringify(payload) }),
  locations: () => request<import("./types").Location[]>("/api/locations"),
  createLocation: (payload: Record<string, unknown>) =>
    request("/api/locations", { method: "POST", body: JSON.stringify(payload) }),
  inventory: () => request<import("./types").Balance[]>("/api/inventory"),
  movements: (params = "") => request<import("./types").Movement[]>(`/api/movements${params}`),
  shipments: (direction?: string) =>
    request<import("./types").Shipment[]>(`/api/shipments${direction ? `?direction=${direction}` : ""}`),
  createShipment: (payload: Record<string, unknown>) =>
    request("/api/shipments", { method: "POST", body: JSON.stringify(payload) }),
  reorder: () => request<import("./types").ReorderRow[]>("/api/reorder"),
  notifications: () => request<import("./types").Notification[]>("/api/notifications"),
  ackNotification: (id: number) => request(`/api/notifications/${id}/ack`, { method: "POST" }),
  reservations: () => request<import("./types").Reservation[]>("/api/reservations"),
  lookup: (code: string) => request<import("./types").ScanLookup>(`/api/scan/lookup?code=${encodeURIComponent(code)}`),
  decode: async (file: File) => {
    const data = new FormData();
    data.append("file", file);
    const response = await fetch("/api/scan/decode", { method: "POST", body: data });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail?.message ?? "Scan image could not be decoded");
    }
    return response.json() as Promise<import("./types").ScanLookup>;
  },
  command: (name: string, payload: Record<string, unknown>) =>
    request(`/api/commands/${name}`, {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ actor: "floor-operator", ...payload }),
    }),
  onHandReport: () => request<{ sku_totals: Array<Record<string, string | number>>; locations: import("./types").Balance[] }>("/api/reports/on-hand"),
  slowMovers: () => request<Array<Record<string, string | number | null>>>("/api/reports/slow-movers"),
  aging: () => request<Array<Record<string, string | number | null>>>("/api/reports/aging"),
};

export function formatPlantTime(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-US", {
    timeZone,
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}
