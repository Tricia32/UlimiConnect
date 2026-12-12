import { useState, type FormEvent } from "react";
import { api, ApiError, query } from "../api/client";
import { useResource } from "../api/hooks";
import type { DriverRecord, Page, Transporter } from "../api/types";
import { useMe } from "../auth/AuthContext";
import { AsyncBlock, ErrorMessage, LocationFilters, Pager, SelectInput, TextInput } from "../components/ui";
import { useDirectory } from "../components/useDirectory";

export default function DriversPage() {
  const me = useMe();
  const canEdit = me.capabilities.manage_directory;
  const [refrigerated, setRefrigerated] = useState(false);
  const dir = useDirectory<DriverRecord>("/operations/drivers/", { refrigerated: refrigerated || undefined });
  const [editing, setEditing] = useState<DriverRecord | null>(null);
  const [adding, setAdding] = useState(false);

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Drivers</h1>
          <p className="muted">Drivers sign in to the Ulimi Connect app to see their jobs, update progress and upload proof of delivery.</p>
        </div>
        {canEdit && !adding && <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Add driver account</button>}
      </div>
      {adding && <NewDriverForm onDone={() => { setAdding(false); dir.resource.reload(); }} onCancel={() => setAdding(false)} />}
      {editing && <ProfileForm driver={editing} onDone={() => { setEditing(null); dir.resource.reload(); }} onCancel={() => setEditing(null)} />}
      <form className="card filters" role="search" aria-label="Filter drivers" onSubmit={(e) => e.preventDefault()}>
        <TextInput label="Search" placeholder="Name, phone, vehicle or licence" value={dir.search} onChange={(e) => dir.setSearch(e.target.value)} />
        <LocationFilters {...dir.location} onChange={dir.setLocation} />
        <label className="check field"><input type="checkbox" checked={refrigerated} onChange={(e) => setRefrigerated(e.target.checked)} /> Refrigerated vehicles only</label>
      </form>
      <AsyncBlock resource={dir.resource} label="Loading drivers" isEmpty={(p) => p.results.length === 0} empty="No drivers yet.">
        {(p) => (
          <>
            <div className="table-wrap">
              <table className="responsive">
                <thead><tr><th scope="col">Driver</th><th scope="col">Vehicle</th><th scope="col">Transporter</th><th scope="col">Active jobs</th><th scope="col">Status</th>{canEdit && <th scope="col"><span className="sr-only">Actions</span></th>}</tr></thead>
                <tbody>
                  {p.results.map((d) => (
                    <tr key={d.id}>
                      <td data-label="Driver">{d.full_name}<span className="muted small block">{d.phone_number}{d.district ? ` · ${d.district}` : ""}</span></td>
                      <td data-label="Vehicle">
                        {d.profile ? (
                          <>{d.profile.vehicle_registration || "—"}<span className="muted small block">{d.profile.vehicle_description}{d.profile.has_refrigeration ? " · refrigerated" : ""}</span></>
                        ) : <span className="muted">Not recorded</span>}
                      </td>
                      <td data-label="Transporter">{d.transporter_name ?? "—"}</td>
                      <td data-label="Active jobs">{d.active_deliveries}</td>
                      <td data-label="Status">{!d.is_active ? <span className="muted">Account deactivated</span> : d.profile && !d.profile.is_available ? <span className="flag flag-warning">Unavailable</span> : "Available"}</td>
                      {canEdit && <td data-label=""><button type="button" className="btn btn-secondary btn-small" onClick={() => setEditing(d)}>Vehicle details<span className="sr-only"> for {d.full_name}</span></button></td>}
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

function NewDriverForm({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [form, setForm] = useState({ full_name: "", email: "", phone_number: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const [created, setCreated] = useState<{ full_name: string; temporary_password: string } | null>(null);
  const errors = error instanceof ApiError ? error.fieldErrors : {};

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      // Existing user-management endpoint; the 'driver' role is creatable by system administrators.
      const result = await api.post<{ full_name: string; temporary_password: string }>("/auth/users/create/", { ...form, role: "driver" });
      setCreated(result);
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(false);
    }
  }

  if (created) {
    return (
      <div className="card" role="status">
        <h2>Driver account created</h2>
        <p>Give {created.full_name} this temporary password privately. They must change it at first sign-in.</p>
        <p><span className="mono">{created.temporary_password}</span></p>
        <p className="muted small">It will not be shown again. Add their vehicle details next.</p>
        <button type="button" className="btn btn-primary" onClick={onDone}>Done</button>
      </div>
    );
  }

  return (
    <form className="card" onSubmit={save} aria-labelledby="new-driver-heading" noValidate>
      <h2 id="new-driver-heading">Add driver account</h2>
      <ErrorMessage error={error} />
      <div className="grid grid-3">
        <TextInput label="Full name" value={form.full_name} onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))} error={errors.full_name} required />
        <TextInput label="Phone" type="tel" hint="Zambian number, e.g. 0971234567" value={form.phone_number} onChange={(e) => setForm((f) => ({ ...f, phone_number: e.target.value }))} error={errors.phone_number} required />
        <TextInput label="Email" type="email" hint="Required by account management." value={form.email} onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))} error={errors.email} required />
      </div>
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function ProfileForm({ driver, onDone, onCancel }: { driver: DriverRecord; onDone: () => void; onCancel: () => void }) {
  const transporters = useResource<Page<Transporter>>(`/operations/transporters/${query({ is_active: true, page_size: 100 })}`);
  const initial = driver.profile ?? {
    transporter: null, licence_number: "", vehicle_registration: "", vehicle_description: "",
    vehicle_capacity_kg: null, has_refrigeration: false, is_available: true,
  };
  const [form, setForm] = useState({ ...initial, transporter: initial.transporter ?? "", vehicle_capacity_kg: initial.vehicle_capacity_kg?.toString() ?? "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const errors = error instanceof ApiError ? error.fieldErrors : {};

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await api.put(`/operations/drivers/${driver.id}/profile/`, {
        ...form,
        transporter: form.transporter || null,
        vehicle_capacity_kg: form.vehicle_capacity_kg ? Number(form.vehicle_capacity_kg) : null,
      });
      onDone();
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={save} aria-labelledby="profile-heading" noValidate>
      <h2 id="profile-heading">Vehicle details: {driver.full_name}</h2>
      <ErrorMessage error={error} />
      <div className="grid grid-2">
        <SelectInput label="Transporter" value={form.transporter} placeholder="Independent" options={(transporters.data?.results ?? []).map((t) => [t.id, t.name])} onChange={(e) => setForm((f) => ({ ...f, transporter: e.target.value }))} />
        <TextInput label="Driving licence number" value={form.licence_number} onChange={(e) => setForm((f) => ({ ...f, licence_number: e.target.value }))} error={errors.licence_number} />
        <TextInput label="Vehicle registration" value={form.vehicle_registration} onChange={(e) => setForm((f) => ({ ...f, vehicle_registration: e.target.value }))} error={errors.vehicle_registration} />
        <TextInput label="Vehicle description" placeholder="e.g. 3-tonne canter" value={form.vehicle_description} onChange={(e) => setForm((f) => ({ ...f, vehicle_description: e.target.value }))} />
        <TextInput label="Capacity (kg)" type="number" min="0" value={form.vehicle_capacity_kg} onChange={(e) => setForm((f) => ({ ...f, vehicle_capacity_kg: e.target.value }))} />
      </div>
      <label className="check"><input type="checkbox" checked={form.has_refrigeration} onChange={(e) => setForm((f) => ({ ...f, has_refrigeration: e.target.checked }))} /> Refrigerated vehicle</label>
      <label className="check"><input type="checkbox" checked={form.is_available} onChange={(e) => setForm((f) => ({ ...f, is_available: e.target.checked }))} /> Available for new jobs</label>
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
