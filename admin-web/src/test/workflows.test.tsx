import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import DashboardPage from "../pages/DashboardPage";
import DeliveryDetailPage from "../pages/DeliveryDetailPage";
import NewDeliveryPage from "../pages/NewDeliveryPage";
import { ADMIN_ME, makeDelivery, mockFetch, OFFICER_ME } from "./fetchMock";
import { renderSignedIn } from "./render";

const DASHBOARD = {
  counts: { requested: 3, assigned: 2, collected: 1, in_transit: 1, in_progress: 4, completed: 9, cancelled: 1, total: 17, needs_attention: 1 },
  collections_today: 2,
  attention: [
    {
      id: "d9", reference_code: "DL-HOT999", status: "IN_TRANSIT", produce: "Fish", farmer_name: "Mary Banda",
      collection_district: "Chongwe", preferred_date: "2026-12-12",
      alerts: [{ code: "temperature_out_of_range", severity: "critical", message: "1 recorded reading(s) outside 0 to 4 °C (furthest: 9.0 °C)." }],
    },
  ],
  generated_at: "2026-12-12T10:00:00Z",
};

describe("dashboard", () => {
  it("shows live counts and the items needing attention", async () => {
    mockFetch({ "GET /operations/me/": { body: ADMIN_ME }, "GET /operations/dashboard/": { body: DASHBOARD } });
    renderSignedIn(<DashboardPage />);
    const pipeline = await screen.findByRole("region", { name: /delivery pipeline/i });
    expect(within(pipeline).getByText("Awaiting a driver").previousSibling).toHaveTextContent("3");
    expect(within(pipeline).getByText("Delivered").previousSibling).toHaveTextContent("9");
    const today = screen.getByRole("region", { name: "Today" });
    expect(within(today).getByText("In progress").nextSibling).toHaveTextContent("4");
    expect(screen.getByRole("link", { name: "DL-HOT999" })).toHaveAttribute("href", "/deliveries/d9");
    expect(screen.getByText(/outside 0 to 4 °C/)).toBeInTheDocument();
  });

  it("shows an error with retry when the API fails", async () => {
    let fail = true;
    mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/dashboard/": () => (fail ? { status: 500, body: { error: { code: "INTERNAL_SERVER_ERROR", message: "Internal server error", request_id: "r-1" } } } : { body: DASHBOARD }),
    });
    const user = userEvent.setup();
    renderSignedIn(<DashboardPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Internal server error");
    expect(screen.getByText(/r-1/)).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("DL-HOT999")).toBeInTheDocument();
  });
});

describe("delivery detail", () => {
  const route = { route: "/deliveries/d1", path: "/deliveries/:id" };

  it("records collection with the field time and shows the updated timeline", async () => {
    const collected = makeDelivery({
      status: "COLLECTED", status_label: "Collected", allowed_transitions: ["IN_TRANSIT", "DELIVERED", "CANCELLED"],
      events: [...makeDelivery().events, { id: "e3", kind: "STATUS", from_status: "ASSIGNED", to_status: "COLLECTED", message: "Collected.", actor_name: "Admin Demo", actor_role: "system_admin", on_behalf_of_farmer: false, occurred_at: "2026-12-12T10:00:00Z", recorded_at: "2026-12-12T10:00:00Z" }],
    });
    const { calls } = mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/deliveries/d1/": { body: makeDelivery() },
      "GET /operations/drivers/": { body: { count: 0, next: null, previous: null, results: [] } },
      "POST /operations/deliveries/d1/transition/": { body: collected },
    });
    const user = userEvent.setup();
    renderSignedIn(<DeliveryDetailPage />, route);

    await user.selectOptions(await screen.findByLabelText(/what happened/i), "COLLECTED");
    await user.click(screen.getByRole("button", { name: "Save" }));

    const post = calls.find((c) => c.path === "/operations/deliveries/d1/transition/");
    expect(post?.body).toMatchObject({ to_status: "COLLECTED", notify: true });
    expect(new Date((post?.body as { occurred_at: string }).occurred_at).toString()).not.toBe("Invalid Date");
    expect(await screen.findByText("Collected.")).toBeInTheDocument();
  });

  it("requires a reason before cancelling, and shows server errors", async () => {
    const { calls } = mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/deliveries/d1/": { body: makeDelivery() },
      "GET /operations/drivers/": { body: { count: 0, next: null, previous: null, results: [] } },
      "POST /operations/deliveries/d1/transition/": { status: 409, body: { error: { code: "WORKFLOW_STATE_ERROR", message: "This delivery has already been collected." } } },
    });
    const user = userEvent.setup();
    renderSignedIn(<DeliveryDetailPage />, route);
    await user.selectOptions(await screen.findByLabelText(/what happened/i), "CANCELLED");
    expect(screen.getByLabelText(/reason for cancelling/i)).toBeRequired();
    await user.click(screen.getByRole("button", { name: /cancel delivery/i }));
    expect(screen.getByText("Give a reason for cancelling.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await user.type(screen.getByLabelText(/reason for cancelling/i), "Buyer closed for the holiday");
    await user.click(screen.getByRole("button", { name: /cancel delivery/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This delivery has already been collected.");
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ to_status: "CANCELLED", reason: "Buyer closed for the holiday" });
  });

  it("assigns a driver from the available list", async () => {
    const { calls } = mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/deliveries/d1/": { body: makeDelivery({ status: "REQUESTED", driver: null, driver_name: null, allowed_transitions: ["CANCELLED"] }) },
      "GET /operations/drivers/": {
        body: { count: 1, next: null, previous: null, results: [{ id: "dr2", full_name: "Grace Zulu", phone_number: "+260974", email: "", province: "", district: "Chongwe", is_active: true, transporter_name: null, active_deliveries: 0, profile: { transporter: null, licence_number: "", vehicle_registration: "BAZ 9", vehicle_description: "", vehicle_capacity_kg: null, has_refrigeration: false, is_available: true } }] },
      },
      "POST /operations/deliveries/d1/assign/": { body: makeDelivery({ driver_name: "Grace Zulu" }) },
    });
    const user = userEvent.setup();
    renderSignedIn(<DeliveryDetailPage />, route);
    await user.selectOptions(await screen.findByLabelText(/^driver/i), "dr2");
    await user.click(screen.getByRole("button", { name: /assign driver/i }));
    await waitFor(() => expect(calls.some((c) => c.path === "/operations/deliveries/d1/assign/")).toBe(true));
    expect(calls.find((c) => c.path === "/operations/deliveries/d1/assign/")?.body).toEqual({ driver: "dr2", note: "", notify: true });
  });

  it("will not upload a PRCN copy until the uploader confirms it is only a copy", async () => {
    const { calls } = mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/deliveries/d1/": { body: makeDelivery() },
      "GET /operations/drivers/": { body: { count: 0, next: null, previous: null, results: [] } },
      "POST /operations/deliveries/d1/documents/": { status: 201, body: { id: "doc1" } },
    });
    const user = userEvent.setup();
    renderSignedIn(<DeliveryDetailPage />, route);
    await user.click(await screen.findByRole("tab", { name: /documents/i }));
    expect(screen.getAllByText(/does not issue a PRCN/i).length).toBeGreaterThan(0);

    // Before collection only a PRCN copy can be uploaded.
    expect(screen.getByLabelText(/document type/i)).toHaveValue("PRCN");
    await user.type(screen.getByLabelText(/reference number/i), "PRCN-77");
    await user.upload(screen.getByLabelText(/^file/i), new File(["%PDF-1.4"], "prcn.pdf", { type: "application/pdf" }));
    const upload = screen.getByRole("button", { name: "Upload" });
    expect(upload).toBeDisabled();
    await user.click(screen.getByLabelText(/i am uploading a copy of a prcn/i));
    expect(upload).toBeEnabled();
    await user.click(upload);

    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/documents/"))).toBe(true));
    const form = calls.find((c) => c.method === "POST" && c.path.endsWith("/documents/"))!.body as FormData;
    expect(form.get("kind")).toBe("PRCN");
    expect(form.get("acknowledge_copy_only")).toBe("true");
    expect(form.get("reference")).toBe("PRCN-77");
  });

  it("labels temperature readings as recorded, not continuous monitoring", async () => {
    mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/deliveries/d1/": {
        body: makeDelivery({
          cold_chain_required: true, min_temperature: "2.00", max_temperature: "8.00",
          alerts: [{ code: "temperature_out_of_range", severity: "critical", message: "1 recorded reading(s) outside 2 to 8 °C (furthest: 11.5 °C)." }],
          temperature_readings: [{ id: "r1", temperature_c: "11.5", read_at: "2026-12-12T09:30:00Z", source: "DRIVER_REPORTED", source_label: "Reported by driver", location_note: "", recorded_by_name: "Admin Demo", recorded_at: "2026-12-12T09:35:00Z", in_range: false, verified: false }],
        }),
      },
      "GET /operations/drivers/": { body: { count: 0, next: null, previous: null, results: [] } },
      "GET /operations/transporters/": { body: { count: 0, next: null, previous: null, results: [] } },
    });
    const user = userEvent.setup();
    renderSignedIn(<DeliveryDetailPage />, route);
    expect(await screen.findByText(/furthest: 11.5 °C/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /cold chain/i }));
    expect(screen.getByText(/recorded readings, not continuous monitoring/i)).toBeInTheDocument();
    expect(screen.getByText("outside range")).toBeInTheDocument();
    expect(screen.getByText(/self-reported, not verified/i)).toBeInTheDocument();
  });

  it("shows SMS skipped status honestly", async () => {
    mockFetch({
      "GET /operations/me/": { body: ADMIN_ME },
      "GET /operations/deliveries/d1/": {
        body: makeDelivery({ notifications: [{ id: "n1", recipient_role: "farmer", purpose: "ASSIGNMENT", channel: "SMS", status: "SKIPPED", recipient_phone: "+26097…111", body: "Ulimi Connect DL-ABC234: …", sent_at: "2026-12-12T09:00:00Z", provider_reason: "SMS_GATEWAY_NOT_CONFIGURED", created_at: "2026-12-12T09:00:00Z" }] }),
      },
      "GET /operations/drivers/": { body: { count: 0, next: null, previous: null, results: [] } },
    });
    const user = userEvent.setup();
    renderSignedIn(<DeliveryDetailPage />, route);
    await user.click(await screen.findByRole("tab", { name: /consent and sms/i }));
    expect(screen.getByText(/not sent: no sms gateway configured/i)).toBeInTheDocument();
  });
});

describe("officer-assisted request", () => {
  it("cannot be submitted until consent is confirmed, then sends the consent record", async () => {
    const { calls } = mockFetch({
      "GET /operations/me/": { body: OFFICER_ME },
      "GET /operations/farmers/": {
        body: { count: 1, next: null, previous: null, results: [{ id: "f1", farmer_id: "UC-1", full_name: "Mary Banda", phone_number: "+260971", province: "Lusaka", district: "Chongwe", camp: "", village: "Kanakantapa", primary_crop: "Tomatoes", is_verified: true, verification_status: "VERIFIED" }] },
      },
      "POST /operations/deliveries/": { status: 201, body: makeDelivery({ id: "new1" }) },
    });
    const user = userEvent.setup();
    renderSignedIn(<NewDeliveryPage />, { route: "/deliveries/new" });

    await user.type(await screen.findByLabelText(/find farmer/i), "Mary");
    await user.click(await screen.findByRole("button", { name: /mary banda/i }));
    await user.click(screen.getByLabelText("Other recipient"));
    await user.type(screen.getByLabelText(/recipient name/i), "Kabwe Secondary School");
    await user.type(screen.getByLabelText(/^produce/i), "Tomatoes");
    await user.type(screen.getByLabelText(/^quantity/i), "200");
    await user.type(screen.getByLabelText(/delivery address/i), "Kabwe Secondary School kitchen");

    // Officers always see the consent section; it starts unconfirmed.
    expect(screen.getByRole("group", { name: /farmer consent/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /create request/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/confirm that the farmer gave consent/i);
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await user.click(screen.getByLabelText(/i confirm the farmer gave this consent/i));
    await user.click(screen.getByRole("button", { name: /create request/i }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const body = calls.find((c) => c.method === "POST")!.body as Record<string, any>;
    expect(body).toMatchObject({ farmer: "f1", buyer_name: "Kabwe Secondary School", produce: "Tomatoes", quantity: "200" });
    expect(body.consent).toMatchObject({ method: "IN_PERSON_VERBAL", scopes: ["CREATE_REQUEST"], send_sms: true });
    expect(body.consent.statement_read).toMatch(/Ulimi Connect will arrange a driver/);
    expect(body.pickup).toBe("Kanakantapa, Chongwe");
  });
});
