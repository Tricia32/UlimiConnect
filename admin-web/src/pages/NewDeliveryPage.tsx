import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError, query } from "../api/client";
import { useDebounced, useResource } from "../api/hooks";
import type { BuyerRecord, DeliveryDetail, FarmerRecord, MarketplaceDeal, Page } from "../api/types";
import { useMe } from "../auth/AuthContext";
import { ErrorMessage, nowLocalInput, SelectInput, Spinner, TextArea, TextInput, toIso } from "../components/ui";
import { CONSENT_METHODS, CONSENT_SCOPES, COST_PAYERS, DEFAULT_STATEMENT, LANGUAGES } from "../constants";

type RecipientMode = "buyer" | "deal" | "other";

export default function NewDeliveryPage() {
  const me = useMe();
  const navigate = useNavigate();
  const isOfficer = me.access === "officer";

  const [farmer, setFarmer] = useState<FarmerRecord | null>(null);
  const [mode, setMode] = useState<RecipientMode>("buyer");
  const [buyer, setBuyer] = useState<BuyerRecord | null>(null);
  const [dealId, setDealId] = useState("");
  const [form, setForm] = useState({
    produce: "", quantity: "", unit: "kg", buyer_name: "", buyer_phone: "", pickup: "", destination: "",
    delivery_province: "", delivery_district: "", preferred_date: "", requested_delivery_date: "",
    transport_cost_zmw: "", cost_payer: "NOT_AGREED", cold_chain_required: false, min_temperature: "",
    max_temperature: "", channel: "ADMIN_WEB", notes: "",
  });
  const [withConsent, setWithConsent] = useState(isOfficer);
  const [consent, setConsent] = useState({
    method: "IN_PERSON_VERBAL", scopes: ["CREATE_REQUEST"], statement_read: DEFAULT_STATEMENT,
    consent_given_at: nowLocalInput(), language: "en", send_sms: true, confirmed: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const fieldErrors = error instanceof ApiError ? error.fieldErrors : {};

  const deals = useResource<MarketplaceDeal[]>(farmer && mode === "deal" ? `/operations/farmers/${farmer.id}/marketplace-deals/` : null);

  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!farmer) {
      setError(new Error("Choose the farmer first."));
      return;
    }
    if (withConsent && !consent.confirmed) {
      setError(new Error("Confirm that the farmer gave consent as recorded."));
      return;
    }
    setBusy(true);
    setError(undefined);
    const body: Record<string, unknown> = {
      farmer: farmer.id,
      quantity: form.quantity,
      produce: form.produce,
      unit: form.unit,
      pickup: form.pickup || [farmer.village, farmer.camp, farmer.district].filter(Boolean).join(", "),
      destination: form.destination,
      delivery_province: form.delivery_province,
      delivery_district: form.delivery_district,
      preferred_date: form.preferred_date || null,
      requested_delivery_date: form.requested_delivery_date || null,
      transport_cost_zmw: form.transport_cost_zmw || null,
      cost_payer: form.cost_payer,
      cold_chain_required: form.cold_chain_required,
      min_temperature: form.cold_chain_required && form.min_temperature ? form.min_temperature : null,
      max_temperature: form.cold_chain_required && form.max_temperature ? form.max_temperature : null,
      channel: form.channel,
      notes: form.notes,
    };
    if (mode === "buyer" && buyer) body.buyer = buyer.user_id;
    if (mode === "deal" && dealId) body.inquiry = dealId;
    if (mode === "other") {
      body.buyer_name = form.buyer_name;
      body.buyer_phone = form.buyer_phone;
    }
    if (withConsent) {
      body.consent = {
        method: consent.method, scopes: consent.scopes, statement_read: consent.statement_read,
        consent_given_at: toIso(consent.consent_given_at), language: consent.language, send_sms: consent.send_sms,
      };
    }
    try {
      const created = await api.post<DeliveryDetail>("/operations/deliveries/", body);
      navigate(`/deliveries/${created.id}`, { state: { created: true } });
    } catch (err) {
      setError(err as Error);
      window.scrollTo({ top: 0 });
    } finally {
      setBusy(false);
    }
  }

  const selectedDeal = deals.data?.find((d) => d.id === dealId);

  return (
    <form onSubmit={submit} noValidate aria-describedby="new-delivery-intro">
      <div className="page-header">
        <div>
          <h1>New delivery request</h1>
          <p id="new-delivery-intro" className="muted">
            Payment for produce and transport is agreed between farmer and buyer outside the platform. Record the cost here only to coordinate.
          </p>
        </div>
        <Link to="/deliveries" className="btn btn-ghost">Cancel</Link>
      </div>
      <ErrorMessage error={error} />

      <fieldset>
        <legend>Farmer</legend>
        <FarmerPicker value={farmer} onChange={(f) => { setFarmer(f); setDealId(""); }} />
      </fieldset>

      <fieldset>
        <legend>Recipient</legend>
        <div className="actions" role="radiogroup" aria-label="Recipient type">
          {([["buyer", "Buyer on Ulimi Connect"], ["deal", "Marketplace deal"], ["other", "Other recipient"]] as [RecipientMode, string][]).map(([value, label]) => (
            <label key={value} className="check">
              <input type="radio" name="recipient-mode" value={value} checked={mode === value} onChange={() => setMode(value)} /> {label}
            </label>
          ))}
        </div>
        {mode === "buyer" && <BuyerPicker value={buyer} onChange={setBuyer} error={fieldErrors.buyer} />}
        {mode === "deal" &&
          (!farmer ? (
            <p className="muted">Choose the farmer to see their marketplace deals.</p>
          ) : deals.loading ? (
            <Spinner label="Loading deals" />
          ) : deals.error ? (
            <ErrorMessage error={deals.error} onRetry={deals.reload} />
          ) : (
            <SelectInput
              label="Deal"
              hint="Inquiries the farmer has responded to or completed. Produce and buyer are taken from the deal."
              value={dealId}
              placeholder={deals.data?.length ? "Choose a deal" : "This farmer has no open or completed deals"}
              options={(deals.data ?? []).map((d) => [d.id, `${d.listing_reference} · ${d.produce_name} · ${d.buyer_name} (${d.status.toLowerCase()})`])}
              onChange={(e) => setDealId(e.target.value)}
              error={fieldErrors.inquiry}
              required
            />
          ))}
        {mode === "other" && (
          <div className="grid grid-2">
            <TextInput label="Recipient name" value={form.buyer_name} onChange={set("buyer_name")} error={fieldErrors.buyer_name} required />
            <TextInput label="Recipient phone" type="tel" value={form.buyer_phone} onChange={set("buyer_phone")} error={fieldErrors.buyer_phone} />
          </div>
        )}
      </fieldset>

      <fieldset>
        <legend>Produce</legend>
        <div className="grid grid-3">
          <TextInput
            label="Produce"
            value={form.produce}
            placeholder={selectedDeal?.produce_name ?? "e.g. Tomatoes"}
            hint={mode === "deal" ? "Leave blank to use the deal's produce." : undefined}
            onChange={set("produce")}
            error={fieldErrors.produce}
            required={mode !== "deal"}
          />
          <TextInput label="Quantity" type="number" min="0.01" step="0.01" inputMode="decimal" value={form.quantity} onChange={set("quantity")} error={fieldErrors.quantity} required />
          <TextInput label="Unit" value={form.unit} hint="e.g. kg, 50 kg bags, crates" onChange={set("unit")} error={fieldErrors.unit} required={mode !== "deal"} />
        </div>
      </fieldset>

      <fieldset>
        <legend>Route and dates</legend>
        <div className="grid grid-2">
          <TextInput
            label="Collection point"
            value={form.pickup}
            placeholder={farmer ? [farmer.village, farmer.camp, farmer.district].filter(Boolean).join(", ") : "Village, farm or landmark"}
            hint="Leave blank to use the farmer's village and district."
            onChange={set("pickup")}
            error={fieldErrors.pickup}
          />
          <TextInput label="Delivery address" value={form.destination} placeholder="Market, shop or address" onChange={set("destination")} error={fieldErrors.destination} required />
          <TextInput label="Delivery province" value={form.delivery_province} onChange={set("delivery_province")} />
          <TextInput label="Delivery district" value={form.delivery_district} onChange={set("delivery_district")} />
          <TextInput label="Collection date" type="date" value={form.preferred_date} onChange={set("preferred_date")} error={fieldErrors.preferred_date} />
          <TextInput label="Delivery date" type="date" value={form.requested_delivery_date} onChange={set("requested_delivery_date")} error={fieldErrors.requested_delivery_date} />
        </div>
      </fieldset>

      <fieldset>
        <legend>Transport cost</legend>
        <div className="grid grid-2">
          <TextInput label="Transport cost (ZMW)" type="number" min="0" step="0.01" inputMode="decimal" hint="Quoted or agreed. Recorded only; not collected." value={form.transport_cost_zmw} onChange={set("transport_cost_zmw")} error={fieldErrors.transport_cost_zmw} />
          <SelectInput label="Who pays for transport" value={form.cost_payer} options={COST_PAYERS} onChange={set("cost_payer")} />
        </div>
      </fieldset>

      <fieldset>
        <legend>Cold chain (optional)</legend>
        <label className="check">
          <input type="checkbox" checked={form.cold_chain_required} onChange={(e) => setForm((f) => ({ ...f, cold_chain_required: e.target.checked }))} />
          This produce must be kept cold
        </label>
        {form.cold_chain_required && (
          <div className="grid grid-2">
            <TextInput label="Minimum °C" type="number" step="0.1" value={form.min_temperature} onChange={set("min_temperature")} />
            <TextInput label="Maximum °C" type="number" step="0.1" value={form.max_temperature} onChange={set("max_temperature")} />
          </div>
        )}
      </fieldset>

      {!isOfficer && (
        <fieldset>
          <legend>How the request came in</legend>
          <SelectInput label="Channel" value={form.channel} options={[["ADMIN_WEB", "Entered by operations staff"], ["PHONE", "Phone call to staff"]]} onChange={set("channel")} />
          <label className="check">
            <input type="checkbox" checked={withConsent} onChange={(e) => setWithConsent(e.target.checked)} /> I am acting for the farmer and recording their consent
          </label>
        </fieldset>
      )}

      {withConsent && (
        <fieldset aria-describedby="consent-hint">
          <legend>Farmer consent</legend>
          <p id="consent-hint" className="hint">
            Required when you act for a farmer. Read the statement to the farmer in their language. The farmer is sent an SMS confirming what they agreed to.
          </p>
          <div className="grid grid-2">
            <SelectInput label="How consent was given" value={consent.method} options={CONSENT_METHODS} onChange={(e) => setConsent((c) => ({ ...c, method: e.target.value }))} required />
            <TextInput label="When" type="datetime-local" max={nowLocalInput()} value={consent.consent_given_at} onChange={(e) => setConsent((c) => ({ ...c, consent_given_at: e.target.value }))} required />
            <SelectInput label="Language used" value={consent.language} options={LANGUAGES} onChange={(e) => setConsent((c) => ({ ...c, language: e.target.value }))} />
          </div>
          <fieldset>
            <legend>The farmer agreed to</legend>
            {CONSENT_SCOPES.map(([value, label]) => (
              <label key={value} className="check">
                <input
                  type="checkbox"
                  checked={consent.scopes.includes(value)}
                  onChange={(e) => setConsent((c) => ({ ...c, scopes: e.target.checked ? [...c.scopes, value] : c.scopes.filter((s) => s !== value) }))}
                />
                {label}
              </label>
            ))}
          </fieldset>
          <TextArea label="Statement read to the farmer" rows={4} value={consent.statement_read} onChange={(e) => setConsent((c) => ({ ...c, statement_read: e.target.value }))} required />
          <label className="check">
            <input type="checkbox" checked={consent.send_sms} onChange={(e) => setConsent((c) => ({ ...c, send_sms: e.target.checked }))} /> Send the farmer an SMS confirmation
          </label>
          <label className="check">
            <input type="checkbox" checked={consent.confirmed} onChange={(e) => setConsent((c) => ({ ...c, confirmed: e.target.checked }))} required />
            I confirm the farmer gave this consent as recorded above.
          </label>
        </fieldset>
      )}

      <TextArea label="Notes" value={form.notes} onChange={set("notes")} />
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Creating…" : "Create request"}</button>
        <Link to="/deliveries" className="btn btn-ghost">Cancel</Link>
      </div>
    </form>
  );
}

function FarmerPicker({ value, onChange }: { value: FarmerRecord | null; onChange: (f: FarmerRecord | null) => void }) {
  const [search, setSearch] = useState("");
  const debounced = useDebounced(search);
  const results = useResource<Page<FarmerRecord>>(!value && debounced.length >= 2 ? `/operations/farmers/${query({ search: debounced, page_size: 8 })}` : null);

  if (value) {
    return (
      <div className="actions">
        <p className="mb-0">
          <strong>{value.full_name}</strong> · {value.farmer_id || value.phone_number} · {[value.village, value.district, value.province].filter(Boolean).join(", ")}
          {!value.is_verified && <span className="flag flag-warning block">Not verified: requests cannot be created until an officer verifies this farmer.</span>}
        </p>
        <button type="button" className="btn btn-secondary btn-small" onClick={() => onChange(null)}>Change</button>
      </div>
    );
  }
  return (
    <>
      <TextInput label="Find farmer" hint="Name, NRC, phone or farmer ID (at least 2 characters)." value={search} onChange={(e) => setSearch(e.target.value)} required />
      {results.loading && <Spinner label="Searching" />}
      <ErrorMessage error={results.error} onRetry={results.reload} />
      {results.data && (
        results.data.results.length === 0 ? (
          <p className="muted">No farmers found{debounced ? ` for “${debounced}”` : ""} in your area.</p>
        ) : (
          <ul className="pick-list" aria-label="Matching farmers">
            {results.data.results.map((f) => (
              <li key={f.id}>
                <button type="button" className="btn btn-ghost" onClick={() => onChange(f)}>
                  {f.full_name} · {f.district || "no district"} {f.is_verified ? "" : "(not verified)"}
                </button>
              </li>
            ))}
          </ul>
        )
      )}
    </>
  );
}

function BuyerPicker({ value, onChange, error }: { value: BuyerRecord | null; onChange: (b: BuyerRecord | null) => void; error?: string }) {
  const [search, setSearch] = useState("");
  const debounced = useDebounced(search);
  const results = useResource<Page<BuyerRecord>>(!value && debounced.length >= 2 ? `/operations/buyers/${query({ search: debounced, page_size: 8 })}` : null);
  if (value) {
    return (
      <div className="actions">
        <p className="mb-0"><strong>{value.display_name}</strong> · {value.buyer_type_label} · {value.district_text || value.province}</p>
        <button type="button" className="btn btn-secondary btn-small" onClick={() => onChange(null)}>Change</button>
      </div>
    );
  }
  return (
    <>
      <TextInput label="Find buyer" hint="Business or person name, or phone." value={search} onChange={(e) => setSearch(e.target.value)} error={error} />
      {results.loading && <Spinner label="Searching" />}
      <ErrorMessage error={results.error} onRetry={results.reload} />
      {results.data && (
        results.data.results.length === 0 ? (
          <p className="muted">No buyers found.</p>
        ) : (
          <ul className="pick-list" aria-label="Matching buyers">
            {results.data.results.map((b) => (
              <li key={b.id}>
                <button type="button" className="btn btn-ghost" onClick={() => onChange(b)}>
                  {b.display_name} · {b.buyer_type_label} · {b.district_text || b.province || "location not set"}
                </button>
              </li>
            ))}
          </ul>
        )
      )}
    </>
  );
}
