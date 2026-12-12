import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { Transporter } from "../api/types";
import { useMe } from "../auth/AuthContext";
import { AsyncBlock, ErrorMessage, LocationFilters, Pager, SelectInput, TextArea, TextInput, ZAMBIA_PROVINCES } from "../components/ui";
import { useDirectory } from "../components/useDirectory";

const KINDS: [string, string][] = [
  ["COMPANY", "Transport company"],
  ["INDIVIDUAL", "Individual vehicle owner"],
  ["COOPERATIVE", "Cooperative vehicle"],
  ["COLD_CHAIN", "Cold-chain provider"],
];

const EMPTY: Omit<Transporter, "id" | "driver_count"> = {
  name: "", kind: "COMPANY", contact_name: "", phone_number: "", email: "", registration_number: "",
  offers_cold_chain: false, service_area: "", province: "", district: "", notes: "", is_active: true,
};

export default function TransportersPage() {
  const me = useMe();
  const canEdit = me.capabilities.manage_directory;
  const [coldOnly, setColdOnly] = useState(false);
  const dir = useDirectory<Transporter>("/operations/transporters/", { cold_chain: coldOnly || undefined });
  const [editing, setEditing] = useState<Transporter | "new" | null>(null);

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Transporters</h1>
          <p className="muted">Transport companies, vehicle owners and cold-chain providers.</p>
        </div>
        {canEdit && !editing && <button type="button" className="btn btn-primary" onClick={() => setEditing("new")}>Add transporter</button>}
      </div>
      {editing && (
        <TransporterForm
          initial={editing === "new" ? null : editing}
          onDone={() => { setEditing(null); dir.resource.reload(); }}
          onCancel={() => setEditing(null)}
        />
      )}
      <form className="card filters" role="search" aria-label="Filter transporters" onSubmit={(e) => e.preventDefault()}>
        <TextInput label="Search" placeholder="Name, contact, phone or registration" value={dir.search} onChange={(e) => dir.setSearch(e.target.value)} />
        <LocationFilters {...dir.location} onChange={dir.setLocation} />
        <label className="check field"><input type="checkbox" checked={coldOnly} onChange={(e) => setColdOnly(e.target.checked)} /> Cold chain only</label>
      </form>
      <AsyncBlock resource={dir.resource} label="Loading transporters" isEmpty={(p) => p.results.length === 0} empty="No transporters recorded yet.">
        {(p) => (
          <>
            <div className="table-wrap">
              <table className="responsive">
                <thead><tr><th scope="col">Name</th><th scope="col">Contact</th><th scope="col">Area</th><th scope="col">Drivers</th><th scope="col">Status</th>{canEdit && <th scope="col"><span className="sr-only">Actions</span></th>}</tr></thead>
                <tbody>
                  {p.results.map((t) => (
                    <tr key={t.id}>
                      <td data-label="Name">{t.name}<span className="muted small block">{KINDS.find(([k]) => k === t.kind)?.[1]}{t.offers_cold_chain ? " · cold chain" : ""}</span></td>
                      <td data-label="Contact">{t.contact_name || "—"}<span className="muted small block">{t.phone_number}</span></td>
                      <td data-label="Area">{[t.district, t.province].filter(Boolean).join(", ") || "—"}{t.service_area && <span className="muted small block">{t.service_area}</span>}</td>
                      <td data-label="Drivers">{t.driver_count}</td>
                      <td data-label="Status">{t.is_active ? "Active" : <span className="muted">Inactive</span>}</td>
                      {canEdit && <td data-label=""><button type="button" className="btn btn-secondary btn-small" onClick={() => setEditing(t)}>Edit<span className="sr-only"> {t.name}</span></button></td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager count={p.count} page={dir.page} onPage={dir.setPage} />
          </>
        )}
      </AsyncBlock>
    </>
  );
}

function TransporterForm({ initial, onDone, onCancel }: { initial: Transporter | null; onDone: () => void; onCancel: () => void }) {
  const [form, setForm] = useState(initial ? { ...EMPTY, ...initial } : EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const errors = error instanceof ApiError ? error.fieldErrors : {};
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      if (initial) await api.patch(`/operations/transporters/${initial.id}/`, form);
      else await api.post("/operations/transporters/", form);
      onDone();
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={save} aria-labelledby="transporter-form-heading" noValidate>
      <h2 id="transporter-form-heading">{initial ? `Edit ${initial.name}` : "Add transporter"}</h2>
      <ErrorMessage error={error} />
      <div className="grid grid-2">
        <TextInput label="Name" value={form.name} onChange={set("name")} error={errors.name} required />
        <SelectInput label="Type" value={form.kind} options={KINDS} onChange={set("kind")} />
        <TextInput label="Contact person" value={form.contact_name} onChange={set("contact_name")} />
        <TextInput label="Phone" type="tel" value={form.phone_number} onChange={set("phone_number")} error={errors.phone_number} required />
        <TextInput label="Email" type="email" value={form.email} onChange={set("email")} error={errors.email} />
        <TextInput label="Registration number" hint="PACRA or other, if any." value={form.registration_number} onChange={set("registration_number")} />
        <SelectInput label="Province" value={form.province} placeholder="Not set" options={ZAMBIA_PROVINCES.map((p) => [p, p])} onChange={set("province")} />
        <TextInput label="District" value={form.district} onChange={set("district")} />
        <TextInput label="Service area" hint="Districts or routes covered." value={form.service_area} onChange={set("service_area")} />
      </div>
      <label className="check"><input type="checkbox" checked={form.offers_cold_chain} onChange={(e) => setForm((f) => ({ ...f, offers_cold_chain: e.target.checked }))} /> Offers cold storage or refrigerated transport</label>
      <label className="check"><input type="checkbox" checked={form.is_active} onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} /> Active</label>
      <TextArea label="Notes" value={form.notes} onChange={set("notes")} />
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
