import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, apiPath, fetchFileUrl, query } from "../api/client";
import { useResource } from "../api/hooks";
import {
  STATUS_LABELS,
  type AuditEntry,
  type DeliveryDetail,
  type DeliveryDocument,
  type DeliveryStatus,
  type DriverRecord,
  type Page,
  type Reading,
  type Transporter,
} from "../api/types";
import { useMe } from "../auth/AuthContext";
import { CONSENT_METHODS, CONSENT_SCOPES, DEFAULT_STATEMENT } from "../constants";
import {
  AsyncBlock,
  ErrorMessage,
  formatDateTime,
  nowLocalInput,
  SelectInput,
  Spinner,
  TextArea,
  TextInput,
  toIso,
} from "./ui";

type Update = (d: DeliveryDetail) => void;

function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError(undefined);
    try {
      return await fn();
    } catch (err) {
      setError(err as Error);
      return undefined;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run, fieldErrors: error instanceof ApiError ? error.fieldErrors : {} };
}

// ── Assignment ──────────────────────────────────────────────────────

export function AssignPanel({ delivery, onChange }: { delivery: DeliveryDetail; onChange: Update }) {
  const drivers = useResource<Page<DriverRecord>>(`/operations/drivers/${query({ available: true, page_size: 100, refrigerated: delivery.cold_chain_required && !delivery.cold_chain_provider ? true : undefined })}`);
  const [driver, setDriver] = useState("");
  const [note, setNote] = useState("");
  const [notify, setNotify] = useState(true);
  const submit = useSubmit();

  async function assign(event: FormEvent) {
    event.preventDefault();
    const result = await submit.run(() => api.post<DeliveryDetail>(`/operations/deliveries/${delivery.id}/assign/`, { driver, note, notify }));
    if (result) {
      onChange(result);
      setDriver("");
      setNote("");
    }
  }

  return (
    <form onSubmit={assign} aria-labelledby="assign-heading" noValidate>
      <h3 id="assign-heading">{delivery.driver ? "Change driver" : "Assign a driver"}</h3>
      <ErrorMessage error={submit.error} />
      {drivers.error ? (
        <ErrorMessage error={drivers.error} onRetry={drivers.reload} />
      ) : !drivers.data ? (
        <Spinner label="Loading drivers" />
      ) : drivers.data.results.length === 0 ? (
        <p className="muted">
          No available drivers{delivery.cold_chain_required ? " with refrigerated vehicles" : ""}. Add driver accounts on the Drivers page.
        </p>
      ) : (
        <SelectInput
          label="Driver"
          value={driver}
          placeholder="Choose a driver"
          required
          hint={delivery.cold_chain_required ? "Cold chain: refrigerated vehicles only, unless a refrigerated transport provider is recorded." : undefined}
          error={submit.fieldErrors.driver}
          options={drivers.data.results
            .filter((d) => d.id !== delivery.driver)
            .map((d) => [
              d.id,
              `${d.full_name}${d.profile?.vehicle_registration ? ` · ${d.profile.vehicle_registration}` : ""}${d.profile?.has_refrigeration ? " · refrigerated" : ""}${d.district ? ` · ${d.district}` : ""} (${d.active_deliveries} active)`,
            ])}
          onChange={(e) => setDriver(e.target.value)}
        />
      )}
      <TextInput label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
      <label className="check"><input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> Send SMS to the farmer and driver</label>
      <button type="submit" className="btn btn-primary" disabled={!driver || submit.busy}>{submit.busy ? "Assigning…" : "Assign driver"}</button>
    </form>
  );
}

// ── Status ──────────────────────────────────────────────────────────

const TRANSITION_LABELS: Partial<Record<DeliveryStatus, string>> = {
  REQUESTED: "Unassign driver (back to requested)",
  COLLECTED: "Record collection",
  IN_TRANSIT: "Mark in transit",
  DELIVERED: "Record delivery",
  CANCELLED: "Cancel delivery",
};

export function StatusPanel({ delivery, onChange }: { delivery: DeliveryDetail; onChange: Update }) {
  const me = useMe();
  const [target, setTarget] = useState<DeliveryStatus | "">("");
  const [occurredAt, setOccurredAt] = useState(nowLocalInput());
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [notify, setNotify] = useState(true);
  const [localError, setLocalError] = useState<string>();
  const submit = useSubmit();

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!target) return;
    if (target === "CANCELLED" && !reason.trim()) {
      setLocalError("Give a reason for cancelling.");
      return;
    }
    setLocalError(undefined);
    const result = await submit.run(() =>
      api.post<DeliveryDetail>(`/operations/deliveries/${delivery.id}/transition/`, {
        to_status: target, occurred_at: toIso(occurredAt), note, reason, notify,
      }),
    );
    if (result) {
      onChange(result);
      setTarget("");
      setNote("");
      setReason("");
      setOccurredAt(nowLocalInput());
    }
  }

  return (
    <form onSubmit={save} aria-labelledby="status-heading" noValidate>
      <h3 id="status-heading">Record progress</h3>
      <ErrorMessage error={submit.error} />
      <SelectInput
        label="What happened"
        value={target}
        placeholder="Choose"
        required
        options={delivery.allowed_transitions.map((s) => [s, TRANSITION_LABELS[s] ?? STATUS_LABELS[s]])}
        onChange={(e) => setTarget(e.target.value as DeliveryStatus)}
      />
      {target && target !== "REQUESTED" && (
        <TextInput label="When it happened" type="datetime-local" max={nowLocalInput()} value={occurredAt} onChange={(e) => setOccurredAt(e.target.value)} hint="Use the field time if you are entering this later." required />
      )}
      {target === "CANCELLED" && (
        <TextArea label="Reason for cancelling" value={reason} onChange={(e) => { setReason(e.target.value); setLocalError(undefined); }} error={localError ?? submit.fieldErrors.reason} required maxLength={300} />
      )}
      {target === "COLLECTED" && me.access === "officer" && (
        <p className="hint">This is recorded as confirmed by you on the farmer's behalf.</p>
      )}
      <TextInput label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
      <label className="check"><input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> Send SMS updates</label>
      <button type="submit" className={`btn ${target === "CANCELLED" ? "btn-danger" : "btn-primary"}`} disabled={!target || submit.busy}>
        {submit.busy ? "Saving…" : target === "CANCELLED" ? "Cancel delivery" : "Save"}
      </button>
    </form>
  );
}

// ── Timeline ────────────────────────────────────────────────────────

export function TimelinePanel({ delivery }: { delivery: DeliveryDetail }) {
  const events = [...delivery.events].reverse();
  return (
    <>
      <h2>Timeline</h2>
      <p className="muted small">Newest first. Times are when it happened; entries recorded later show both times.</p>
      <ol className="timeline">
        {events.map((e) => {
          const late = Math.abs(new Date(e.recorded_at).getTime() - new Date(e.occurred_at).getTime()) > 10 * 60 * 1000;
          return (
            <li key={e.id} className={`kind-${e.kind.toLowerCase()}`}>
              <strong>{e.message}</strong>
              <span className="muted small block">
                {formatDateTime(e.occurred_at)} · {e.actor_name ?? "System"}
                {e.actor_role ? ` (${e.actor_role.replace(/_/g, " ")})` : ""}
                {e.on_behalf_of_farmer ? " · on behalf of the farmer" : ""}
                {late ? ` · recorded ${formatDateTime(e.recorded_at)}` : ""}
              </span>
            </li>
          );
        })}
      </ol>
    </>
  );
}

// ── Documents ───────────────────────────────────────────────────────

export function DocumentsPanel({ delivery, onUploaded }: { delivery: DeliveryDetail; onUploaded: () => void }) {
  const me = useMe();
  const [preview, setPreview] = useState<DeliveryDocument | null>(null);
  const canAdd = me.capabilities.upload_documents && delivery.status !== "CANCELLED";
  return (
    <>
      <h2>POD and PRCN</h2>
      <div className="notice notice-info">
        <p>{delivery.notices.prcn}</p>
      </div>
      {delivery.documents.length === 0 ? (
        <div className="empty">No documents yet.</div>
      ) : (
        <div className="table-wrap">
          <table className="responsive">
            <thead>
              <tr>
                <th scope="col">Type</th>
                <th scope="col">Reference</th>
                <th scope="col">Uploaded</th>
                <th scope="col">File</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {delivery.documents.map((doc) => (
                <tr key={doc.id}>
                  <td data-label="Type">
                    {doc.kind === "PRCN" ? "PRCN (copy)" : "Proof of delivery"}
                    {doc.issued_by && <span className="muted small block">Issued by {doc.issued_by}</span>}
                  </td>
                  <td data-label="Reference">{doc.reference || <span className="muted">None</span>}</td>
                  <td data-label="Uploaded">
                    {formatDateTime(doc.created_at)}
                    <span className="muted small block">{doc.uploaded_by_name ?? "Unknown"}{doc.uploaded_by_role ? ` (${doc.uploaded_by_role.replace(/_/g, " ")})` : ""}</span>
                  </td>
                  <td data-label="File">
                    {doc.original_filename || "From the mobile app"}
                    {doc.size_bytes ? <span className="muted small block">{(doc.size_bytes / 1024).toFixed(0)} KB</span> : null}
                  </td>
                  <td data-label="">
                    <div className="actions">
                      <button type="button" className="btn btn-secondary btn-small" onClick={() => setPreview(doc)}>Preview</button>
                      <DownloadButton doc={doc} />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canAdd && <UploadForm delivery={delivery} onUploaded={onUploaded} />}
      {preview && <PreviewDialog doc={preview} onClose={() => setPreview(null)} />}
    </>
  );
}

function DownloadButton({ doc }: { doc: DeliveryDocument }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  async function download() {
    setBusy(true);
    setError(undefined);
    try {
      const file = await fetchFileUrl(apiPath(doc.download_url), false);
      const link = document.createElement("a");
      link.href = file.url;
      link.download = file.filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(file.url), 1000);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" className="btn btn-secondary btn-small" onClick={download} disabled={busy}>{busy ? "Downloading…" : "Download"}</button>
      {error && <span className="field-error" role="alert">{error}</span>}
    </>
  );
}

function PreviewDialog({ doc, onClose }: { doc: DeliveryDocument; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [file, setFile] = useState<{ url: string; type: string }>();
  const [error, setError] = useState<Error>();

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open && typeof dialog.showModal === "function") dialog.showModal();
    let url: string | undefined;
    fetchFileUrl(apiPath(doc.download_url), true)
      .then((result) => {
        url = result.url;
        setFile(result);
      })
      .catch(setError);
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [doc]);

  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="preview-title">
      <div className="card-header">
        <h2 id="preview-title">{doc.kind === "PRCN" ? "PRCN copy" : "Proof of delivery"} {doc.reference}</h2>
        <button type="button" className="btn btn-secondary btn-small" onClick={() => { ref.current?.close(); onClose(); }}>Close</button>
      </div>
      {doc.notice && <div className="notice notice-info"><p>{doc.notice}</p></div>}
      <ErrorMessage error={error} />
      {!file && !error && <Spinner label="Loading preview" />}
      {file && (file.type === "application/pdf" ? (
        <iframe className="preview-frame" src={file.url} title={`Preview of ${doc.reference || doc.kind}`} sandbox="" />
      ) : (
        <img className="preview-image" src={file.url} alt={`${doc.kind} ${doc.reference}`} />
      ))}
      {doc.sha256 && <p className="muted small">SHA-256: <span className="mono">{doc.sha256}</span></p>}
    </dialog>
  );
}

function UploadForm({ delivery, onUploaded }: { delivery: DeliveryDetail; onUploaded: () => void }) {
  const podAllowed = ["COLLECTED", "IN_TRANSIT", "DELIVERED"].includes(delivery.status);
  const [kind, setKind] = useState<"POD" | "PRCN">(podAllowed ? "POD" : "PRCN");
  const [reference, setReference] = useState("");
  const [issuedBy, setIssuedBy] = useState("");
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [done, setDone] = useState(false);
  const [fileKey, setFileKey] = useState(0);
  const submit = useSubmit();
  const tooBig = file ? file.size > 10 * 1024 * 1024 : false;

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    const body = new FormData();
    body.set("kind", kind);
    body.set("reference", reference);
    body.set("issued_by", issuedBy);
    body.set("notes", notes);
    body.set("acknowledge_copy_only", String(acknowledged));
    body.set("file", file);
    const result = await submit.run(() => api.post(`/operations/deliveries/${delivery.id}/documents/`, body));
    if (result) {
      setDone(true);
      setReference("");
      setIssuedBy("");
      setNotes("");
      setFile(null);
      setAcknowledged(false);
      setFileKey((k) => k + 1);
      onUploaded();
    }
  }

  return (
    <form onSubmit={upload} className="card" aria-labelledby="upload-heading" style={{ marginTop: "1rem" }} noValidate>
      <h3 id="upload-heading">Upload a document</h3>
      {done && <div className="notice notice-success" role="status">Document uploaded.</div>}
      <ErrorMessage error={submit.error} />
      <div className="grid grid-2">
        <SelectInput
          label="Document type"
          value={kind}
          options={[
            ...(podAllowed ? [["POD", "Proof of delivery (POD)"] as [string, string]] : []),
            ["PRCN", "PRCN (Produce Receipt and Certification Note), copy"],
          ]}
          hint={podAllowed ? undefined : "A POD can be added once the produce is collected."}
          onChange={(e) => { setKind(e.target.value as "POD" | "PRCN"); setDone(false); }}
        />
        <TextInput label="Reference number on the document" value={reference} onChange={(e) => setReference(e.target.value)} error={submit.fieldErrors.reference} required maxLength={100} />
        <TextInput label="Issued by (as written on it)" value={issuedBy} onChange={(e) => setIssuedBy(e.target.value)} maxLength={150} />
        <TextInput label="Notes" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={300} />
      </div>
      <TextInput
        key={fileKey}
        label="File"
        type="file"
        accept="application/pdf,image/jpeg,image/png"
        hint="PDF, JPEG or PNG, up to 10 MB. On slow connections, prefer a photo under 1 MB."
        error={tooBig ? "This file is larger than 10 MB." : submit.fieldErrors.file}
        onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        required
      />
      {kind === "PRCN" && (
        <label className="check">
          <input type="checkbox" checked={acknowledged} onChange={(e) => setAcknowledged(e.target.checked)} required />
          I am uploading a copy of a PRCN. This does not issue the PRCN, certify the produce or approve any payment.
        </label>
      )}
      {submit.fieldErrors.acknowledge_copy_only && <p className="field-error">{submit.fieldErrors.acknowledge_copy_only}</p>}
      <button type="submit" className="btn btn-primary" disabled={!file || !reference || tooBig || submit.busy || (kind === "PRCN" && !acknowledged)}>
        {submit.busy ? "Uploading…" : "Upload"}
      </button>
    </form>
  );
}

// ── Cold chain ──────────────────────────────────────────────────────

const READING_SOURCES: [string, string][] = [
  ["DRIVER_REPORTED", "Reported by driver"],
  ["PROVIDER_REPORTED", "Reported by cold-chain provider"],
  ["STAFF_OBSERVED", "Read by me or another officer on site"],
  ["LOGGER_TRANSCRIBED", "Copied from a data logger display or printout"],
];

export function ColdChainPanel({ delivery, onChange, reload }: { delivery: DeliveryDetail; onChange: Update; reload: () => void }) {
  const me = useMe();
  const open = !["DELIVERED", "CANCELLED"].includes(delivery.status);
  const hasRange = delivery.min_temperature !== null && delivery.max_temperature !== null;
  return (
    <>
      <h2>Cold chain</h2>
      <div className="notice notice-warning">
        <p><strong>Recorded readings, not continuous monitoring.</strong> {delivery.notices.temperature}</p>
      </div>
      {!delivery.cold_chain_required && !hasRange && <p className="muted">This delivery is not marked as needing cold chain.</p>}
      {hasRange && (
        <dl className="facts">
          <dt>Required range</dt>
          <dd>{Number(delivery.min_temperature)} to {Number(delivery.max_temperature)} °C</dd>
          <dt>Provider</dt>
          <dd>{delivery.cold_chain_provider_name ?? "Not recorded"}{delivery.cold_chain_provider_role ? ` (${delivery.cold_chain_provider_role.toLowerCase()})` : ""}</dd>
          <dt>Expected readings</dt>
          <dd>Every {delivery.reading_interval_minutes} minutes while moving</dd>
        </dl>
      )}
      {open && me.capabilities.record_readings && <ColdChainForm delivery={delivery} onChange={onChange} />}
      <h3 style={{ marginTop: "1rem" }}>Readings</h3>
      {delivery.temperature_readings.length === 0 ? (
        <div className="empty">No readings recorded.</div>
      ) : (
        <ReadingsTable readings={delivery.temperature_readings} />
      )}
      {hasRange && delivery.status !== "CANCELLED" && me.capabilities.record_readings && <ReadingForm delivery={delivery} onSaved={reload} />}
    </>
  );
}

function ReadingsTable({ readings }: { readings: Reading[] }) {
  return (
    <div className="table-wrap">
      <table className="responsive">
        <thead>
          <tr>
            <th scope="col">Read at</th>
            <th scope="col">Temperature</th>
            <th scope="col">Source</th>
            <th scope="col">Entered by</th>
          </tr>
        </thead>
        <tbody>
          {[...readings].reverse().map((r) => (
            <tr key={r.id}>
              <td data-label="Read at">{formatDateTime(r.read_at)}{r.location_note && <span className="muted small block">{r.location_note}</span>}</td>
              <td data-label="Temperature">
                {Number(r.temperature_c)} °C{" "}
                {r.in_range === false ? <span className="flag flag-critical">outside range</span> : r.in_range ? <span className="muted small">in range</span> : null}
              </td>
              <td data-label="Source">{r.source_label}<span className="tag block">Self-reported, not verified</span></td>
              <td data-label="Entered by">{r.recorded_by_name ?? "—"}<span className="muted small block">{formatDateTime(r.recorded_at)}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ColdChainForm({ delivery, onChange }: { delivery: DeliveryDetail; onChange: Update }) {
  const providers = useResource<Page<Transporter>>(`/operations/transporters/${query({ cold_chain: true, is_active: true, page_size: 100 })}`);
  const [form, setForm] = useState({
    min_temperature: delivery.min_temperature ?? "",
    max_temperature: delivery.max_temperature ?? "",
    cold_chain_provider: delivery.cold_chain_provider ?? "",
    cold_chain_provider_role: delivery.cold_chain_provider_role || "TRANSPORT",
    reading_interval_minutes: String(delivery.reading_interval_minutes),
  });
  const [saved, setSaved] = useState(false);
  const submit = useSubmit();
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaved(false);
    const result = await submit.run(() =>
      api.put<DeliveryDetail>(`/operations/deliveries/${delivery.id}/cold-chain/`, {
        ...form,
        cold_chain_provider: form.cold_chain_provider || null,
        reading_interval_minutes: Number(form.reading_interval_minutes),
      }),
    );
    if (result) {
      onChange(result);
      setSaved(true);
    }
  }

  return (
    <form onSubmit={save} aria-labelledby="cold-heading" className="card" style={{ marginTop: "1rem" }} noValidate>
      <h3 id="cold-heading">Temperature requirement</h3>
      {saved && <div className="notice notice-success" role="status">Saved.</div>}
      <ErrorMessage error={submit.error} />
      <div className="grid grid-3">
        <TextInput label="Minimum °C" type="number" step="0.1" value={form.min_temperature} onChange={set("min_temperature")} error={submit.fieldErrors.min_temperature} required />
        <TextInput label="Maximum °C" type="number" step="0.1" value={form.max_temperature} onChange={set("max_temperature")} error={submit.fieldErrors.max_temperature} required />
        <TextInput label="Expected reading every (minutes)" type="number" min="5" value={form.reading_interval_minutes} onChange={set("reading_interval_minutes")} required />
        <SelectInput
          label="Cold-chain provider"
          value={form.cold_chain_provider}
          placeholder={providers.loading ? "Loading…" : "None recorded"}
          options={(providers.data?.results ?? []).map((p) => [p.id, p.name])}
          onChange={set("cold_chain_provider")}
          hint="Transporters marked as offering cold chain."
        />
        <SelectInput label="Provider role" value={form.cold_chain_provider_role} options={[["TRANSPORT", "Refrigerated transport"], ["STORAGE", "Cold storage"], ["BOTH", "Storage and transport"]]} onChange={set("cold_chain_provider_role")} />
      </div>
      <button type="submit" className="btn btn-primary" disabled={submit.busy}>{submit.busy ? "Saving…" : "Save requirement"}</button>
    </form>
  );
}

function ReadingForm({ delivery, onSaved }: { delivery: DeliveryDetail; onSaved: () => void }) {
  const [form, setForm] = useState({ temperature_c: "", read_at: nowLocalInput(), source: "DRIVER_REPORTED", location_note: "" });
  const submit = useSubmit();
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    const result = await submit.run(() =>
      api.post(`/operations/deliveries/${delivery.id}/readings/`, { ...form, read_at: toIso(form.read_at) }),
    );
    if (result) {
      setForm({ temperature_c: "", read_at: nowLocalInput(), source: form.source, location_note: "" });
      onSaved();
    }
  }

  return (
    <form onSubmit={save} aria-labelledby="reading-heading" className="card" style={{ marginTop: "1rem" }} noValidate>
      <h3 id="reading-heading">Record a reading</h3>
      <ErrorMessage error={submit.error} />
      <div className="grid grid-2">
        <TextInput label="Temperature °C" type="number" step="0.1" inputMode="decimal" value={form.temperature_c} onChange={set("temperature_c")} error={submit.fieldErrors.temperature_c} required />
        <TextInput label="Time it was read" type="datetime-local" max={nowLocalInput()} value={form.read_at} onChange={set("read_at")} required />
        <SelectInput label="Where the reading came from" value={form.source} options={READING_SOURCES} onChange={set("source")} />
        <TextInput label="Location (optional)" value={form.location_note} onChange={set("location_note")} maxLength={120} />
      </div>
      <button type="submit" className="btn btn-primary" disabled={!form.temperature_c || submit.busy}>{submit.busy ? "Saving…" : "Add reading"}</button>
    </form>
  );
}

// ── Consent and SMS ─────────────────────────────────────────────────

export function ConsentPanel({ delivery, onRecorded }: { delivery: DeliveryDetail; onRecorded: () => void }) {
  const me = useMe();
  const [show, setShow] = useState(false);
  return (
    <>
      <div className="card-header">
        <h2>Farmer consent</h2>
        {me.capabilities.record_consent && delivery.status !== "CANCELLED" && !show && (
          <button type="button" className="btn btn-secondary btn-small" onClick={() => setShow(true)}>Record consent</button>
        )}
      </div>
      {delivery.consents.length === 0 ? (
        <p className="muted">
          No consent recorded.{" "}
          {delivery.channel === "FARMER_APP" ? "The farmer made this request in the app themselves." : ""}
        </p>
      ) : (
        <ul className="timeline">
          {delivery.consents.map((c) => (
            <li key={c.id}>
              <strong>{c.method_label}</strong>, recorded by {c.officer_name}, {formatDateTime(c.consent_given_at)} ({c.language})
              <ul className="small">
                {c.scopes.map((s) => <li key={s}>{CONSENT_SCOPES.find(([v]) => v === s)?.[1] ?? s}</li>)}
              </ul>
              <details className="small">
                <summary>Statement read to the farmer</summary>
                <p>{c.statement_read}</p>
              </details>
              <span className="muted small block">SMS confirmation: {c.sms_status ? c.sms_status.toLowerCase() : "not sent"}</span>
            </li>
          ))}
        </ul>
      )}
      {show && <ConsentForm delivery={delivery} onDone={() => { setShow(false); onRecorded(); }} onCancel={() => setShow(false)} />}
    </>
  );
}

function ConsentForm({ delivery, onDone, onCancel }: { delivery: DeliveryDetail; onDone: () => void; onCancel: () => void }) {
  const [form, setForm] = useState({
    method: "IN_PERSON_VERBAL", scopes: ["CONFIRM_HANDOVER"], statement_read: DEFAULT_STATEMENT,
    consent_given_at: nowLocalInput(), language: "en", send_sms: true, confirmed: false,
  });
  const submit = useSubmit();
  async function save(event: FormEvent) {
    event.preventDefault();
    const { confirmed: _confirmed, ...rest } = form;
    void _confirmed;
    const result = await submit.run(() =>
      api.post(`/operations/deliveries/${delivery.id}/consents/`, { ...rest, consent_given_at: toIso(form.consent_given_at) }),
    );
    if (result) onDone();
  }
  return (
    <form onSubmit={save} className="card" aria-labelledby="consent-form-heading" noValidate>
      <h3 id="consent-form-heading">Record farmer consent</h3>
      <ErrorMessage error={submit.error} />
      <div className="grid grid-2">
        <SelectInput label="How consent was given" value={form.method} options={CONSENT_METHODS} onChange={(e) => setForm((f) => ({ ...f, method: e.target.value }))} />
        <TextInput label="When" type="datetime-local" max={nowLocalInput()} value={form.consent_given_at} onChange={(e) => setForm((f) => ({ ...f, consent_given_at: e.target.value }))} required />
      </div>
      <fieldset>
        <legend>The farmer agreed to</legend>
        {CONSENT_SCOPES.map(([value, label]) => (
          <label key={value} className="check">
            <input
              type="checkbox"
              checked={form.scopes.includes(value)}
              onChange={(e) => setForm((f) => ({ ...f, scopes: e.target.checked ? [...f.scopes, value] : f.scopes.filter((s) => s !== value) }))}
            />
            {label}
          </label>
        ))}
      </fieldset>
      <TextArea label="Statement read to the farmer" rows={4} value={form.statement_read} onChange={(e) => setForm((f) => ({ ...f, statement_read: e.target.value }))} required />
      <label className="check"><input type="checkbox" checked={form.send_sms} onChange={(e) => setForm((f) => ({ ...f, send_sms: e.target.checked }))} /> Send the farmer an SMS confirmation</label>
      <label className="check"><input type="checkbox" checked={form.confirmed} onChange={(e) => setForm((f) => ({ ...f, confirmed: e.target.checked }))} /> I confirm the farmer gave this consent as recorded.</label>
      <div className="actions">
        <button type="submit" className="btn btn-primary" disabled={!form.confirmed || form.scopes.length === 0 || submit.busy}>{submit.busy ? "Saving…" : "Save consent"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

const SMS_STATUS_TEXT: Record<string, string> = {
  SENT: "Accepted by the SMS gateway",
  DELIVERED: "Delivered",
  FAILED: "Failed to send",
  SKIPPED: "Not sent: no SMS gateway configured",
  PENDING: "Waiting to send",
};

export function SmsPanel({ delivery }: { delivery: DeliveryDetail }) {
  return (
    <>
      <h2 style={{ marginTop: "1.25rem" }}>SMS and USSD</h2>
      <div className="notice notice-info">
        <p>{delivery.unsupported.sms_delivery_receipts}</p>
        <p>{delivery.unsupported.ussd_status}</p>
      </div>
      {delivery.notifications.length === 0 ? (
        <div className="empty">No SMS sent for this delivery.</div>
      ) : (
        <div className="table-wrap">
          <table className="responsive">
            <thead>
              <tr>
                <th scope="col">To</th>
                <th scope="col">Message</th>
                <th scope="col">Status</th>
                <th scope="col">Time</th>
              </tr>
            </thead>
            <tbody>
              {delivery.notifications.map((n) => (
                <tr key={n.id}>
                  <td data-label="To">{n.recipient_role}<span className="muted small block">{n.recipient_phone}</span></td>
                  <td data-label="Message" className="small">{n.body}</td>
                  <td data-label="Status">
                    <span className={n.status === "FAILED" ? "flag flag-critical" : n.status === "SKIPPED" ? "flag flag-warning" : ""}>{SMS_STATUS_TEXT[n.status] ?? n.status}</span>
                  </td>
                  <td data-label="Time">{formatDateTime(n.sent_at ?? n.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// ── Audit ───────────────────────────────────────────────────────────

export function AuditPanel({ deliveryId }: { deliveryId: string }) {
  const audit = useResource<AuditEntry[]>(`/operations/deliveries/${deliveryId}/audit/`);
  return (
    <>
      <h2>Audit history</h2>
      <p className="muted small">Field-level changes to this delivery, its documents, readings and consent records.</p>
      <AsyncBlock resource={audit} label="Loading audit history" isEmpty={(rows) => rows.length === 0} empty="No changes recorded.">
        {(rows) => (
          <div className="table-wrap">
            <table className="responsive">
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Who</th>
                  <th scope="col">What</th>
                  <th scope="col">Changes</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((e) => (
                  <tr key={e.id}>
                    <td data-label="When">{formatDateTime(e.timestamp)}</td>
                    <td data-label="Who">{e.actor_name}</td>
                    <td data-label="What">{e.action} {e.object_type.replace(/([a-z])([A-Z])/g, "$1 $2")}</td>
                    <td data-label="Changes" className="small">
                      {e.changes
                        ? Object.entries(e.changes).map(([field, [before, after]]) => (
                            <span key={field} className="block">
                              <strong>{field.replace(/_/g, " ")}</strong>: {before === "None" ? "—" : before} → {after === "None" ? "—" : after}
                            </span>
                          ))
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </AsyncBlock>
    </>
  );
}
