import { vi } from "vitest";

/**
 * Test-only stand-in for the network. Routes are "METHOD /path" (path without /api/v1 and
 * without the query string) mapped to a status and JSON body, or to a function of the request.
 */
export type Handler = { status?: number; body?: unknown } | ((init: RequestInit & { url: string }) => { status?: number; body?: unknown });

export interface Call {
  method: string;
  path: string;
  url: string;
  body: unknown;
  headers: Record<string, string>;
}

export function mockFetch(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const method = (init.method ?? "GET").toUpperCase();
    const path = url.replace(/^.*\/api\/v1/, "").split("?")[0];
    let body: unknown = init.body;
    if (typeof init.body === "string") {
      try {
        body = JSON.parse(init.body);
      } catch {
        /* keep raw */
      }
    }
    calls.push({ method, path, url, body, headers: (init.headers ?? {}) as Record<string, string> });
    const handler = routes[`${method} ${path}`];
    if (!handler) return new Response(JSON.stringify({ error: { code: "NOT_FOUND", message: `No mock for ${method} ${path}` } }), { status: 404 });
    const result = typeof handler === "function" ? handler({ ...init, url }) : handler;
    return new Response(result.body === undefined ? null : JSON.stringify(result.body), {
      status: result.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fn);
  return { fn, calls };
}

export const ADMIN_ME = {
  access: "admin",
  user: { id: "u1", full_name: "Admin Demo", role: "system_admin", district: "", province: "" },
  capabilities: {
    manage_directory: true, assign_drivers: true, manage_officer_access: true, create_requests: true,
    upload_documents: true, record_consent: true, record_readings: true,
  },
};

export const OFFICER_ME = {
  access: "officer",
  user: { id: "u2", full_name: "Officer Demo", role: "camp_extension_officer", district: "Chongwe", province: "Lusaka" },
  capabilities: {
    manage_directory: false, assign_drivers: false, manage_officer_access: false, create_requests: true,
    upload_documents: true, record_consent: true, record_readings: true,
  },
};

export function makeDelivery(overrides: Record<string, unknown> = {}) {
  return {
    id: "d1", reference_code: "DL-ABC234", status: "ASSIGNED", status_label: "Assigned", farmer: "f1",
    farmer_name: "Mary Banda", recipient: "Chipo's Kitchen", produce: "Tomatoes", quantity: "500.00", unit: "kg",
    collection_district: "Chongwe", delivery_district: "Lusaka", pickup: "Farm gate", destination: "Soweto Market",
    preferred_date: "2026-12-14", requested_delivery_date: null, driver_name: "Joseph Mwale", cold_chain_required: false,
    channel: "ADMIN_WEB", alerts: [], created_at: "2026-12-12T08:00:00Z", updated_at: "2026-12-12T08:00:00Z",
    farmer_phone: "+260971111111", buyer: "b1", buyer_name: "", buyer_phone: "", recipient_phone: "+260972222222",
    inquiry: null, inquiry_summary: null, collection_province: "Lusaka", delivery_province: "Lusaka",
    transport_cost_zmw: "450.00", cost_payer: "BUYER", cost_payer_label: "Buyer", driver: "dr1",
    driver_phone: "+260973333333", vehicle: { registration: "ABC 1234", description: "", has_refrigeration: false },
    transporter: null, transporter_name: null, min_temperature: null, max_temperature: null,
    cold_chain_provider: null, cold_chain_provider_name: null, cold_chain_provider_role: "", reading_interval_minutes: 120,
    channel_label: "Operations web app", notes: "", cancellation_reason: "", created_by_name: "Admin Demo",
    assigned_at: "2026-12-12T09:00:00Z", collected_at: null, in_transit_at: null, delivered_at: null, cancelled_at: null,
    events: [
      { id: "e1", kind: "STATUS", from_status: "", to_status: "REQUESTED", message: "Delivery requested via operations web app.", actor_name: "Admin Demo", actor_role: "system_admin", on_behalf_of_farmer: false, occurred_at: "2026-12-12T08:00:00Z", recorded_at: "2026-12-12T08:00:00Z" },
      { id: "e2", kind: "STATUS", from_status: "REQUESTED", to_status: "ASSIGNED", message: "Joseph Mwale assigned.", actor_name: "Admin Demo", actor_role: "system_admin", on_behalf_of_farmer: false, occurred_at: "2026-12-12T09:00:00Z", recorded_at: "2026-12-12T09:00:00Z" },
    ],
    documents: [], temperature_readings: [], consents: [], notifications: [],
    allowed_transitions: ["REQUESTED", "COLLECTED", "CANCELLED"], can_assign: true, can_edit: true,
    notices: {
      prcn: "This is an uploaded copy of a Produce Receipt and Certification Note. Uploading it does not issue a PRCN, certify the produce, or approve any payment.",
      temperature: "Temperatures here were read and entered by people. They are spot checks, not verified continuous monitoring.",
    },
    unsupported: { ussd_status: "Farmers cannot yet check delivery status over USSD.", sms_delivery_receipts: "SMS status is what the gateway reported." },
    ...overrides,
  };
}
