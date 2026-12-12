import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { ApiError } from "../api/client";
import { STATUS_LABELS, type Alert, type DeliveryStatus } from "../api/types";

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}…
    </div>
  );
}

export function ErrorMessage({ error, onRetry }: { error: Error | undefined; onRetry?: () => void }) {
  if (!error) return null;
  const requestId = error instanceof ApiError ? error.requestId : null;
  return (
    <div className="notice notice-error" role="alert">
      <p>{error.message}</p>
      {requestId && <p className="muted small">Reference for support: {requestId}</p>}
      {onRetry && (
        <button type="button" className="btn btn-secondary btn-small" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Loading → error → empty → content, in one place. */
export function AsyncBlock<T>({
  resource,
  empty,
  isEmpty,
  children,
  label,
}: {
  resource: { data: T | undefined; error: Error | undefined; loading: boolean; reload: () => void };
  empty?: ReactNode;
  isEmpty?: (data: T) => boolean;
  children: (data: T) => ReactNode;
  label?: string;
}) {
  if (resource.error) return <ErrorMessage error={resource.error} onRetry={resource.reload} />;
  if (resource.data === undefined) return <Spinner label={label} />;
  if (isEmpty?.(resource.data)) return <div className="empty">{empty ?? "Nothing to show."}</div>;
  return (
    <div aria-busy={resource.loading} className={resource.loading ? "refreshing" : undefined}>
      {children(resource.data)}
    </div>
  );
}

export function StatusBadge({ status }: { status: DeliveryStatus }) {
  return <span className={`badge badge-${status.toLowerCase()}`}>{STATUS_LABELS[status] ?? status}</span>;
}

export function AlertList({ alerts, compact = false }: { alerts: Alert[]; compact?: boolean }) {
  if (!alerts.length) return null;
  if (compact) {
    const worst = alerts.find((a) => a.severity === "critical") ?? alerts.find((a) => a.severity === "warning") ?? alerts[0];
    return (
      <span className={`flag flag-${worst.severity}`} title={alerts.map((a) => a.message).join("\n")}>
        <span aria-hidden="true">{worst.severity === "critical" ? "▲" : "●"}</span> {alerts.length} {alerts.length === 1 ? "issue" : "issues"}
        <span className="sr-only">: {alerts.map((a) => a.message).join(" ")}</span>
      </span>
    );
  }
  return (
    <ul className="alerts">
      {alerts.map((a) => (
        <li key={a.code} className={`flag flag-${a.severity}`}>
          <strong>{a.severity === "critical" ? "Critical" : a.severity === "warning" ? "Attention" : "Note"}:</strong> {a.message}
        </li>
      ))}
    </ul>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  required?: boolean;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean; required?: boolean }) => ReactNode;
}

/** Label, hint and error wired to the control with ids for screen readers. */
export function Field({ label, hint, error, required, children }: FieldProps) {
  const id = useId();
  const describedBy = [hint ? `${id}-hint` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div className={`field${error ? " field-invalid" : ""}`}>
      <label htmlFor={id}>
        {label}
        {required && <span className="required" aria-hidden="true"> *</span>}
      </label>
      {hint && (
        <p id={`${id}-hint`} className="hint">
          {hint}
        </p>
      )}
      {children({ id, "aria-describedby": describedBy, "aria-invalid": error ? true : undefined, required })}
      {error && (
        <p id={`${id}-error`} className="field-error">
          {error}
        </p>
      )}
    </div>
  );
}

export function TextInput({ label, hint, error, ...props }: { label: string; hint?: string; error?: string } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <Field label={label} hint={hint} error={error} required={props.required}>
      {(a11y) => <input {...props} {...a11y} />}
    </Field>
  );
}

export function SelectInput({
  label,
  hint,
  error,
  options,
  placeholder,
  ...props
}: { label: string; hint?: string; error?: string; options: [string, string][]; placeholder?: string } & SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <Field label={label} hint={hint} error={error} required={props.required}>
      {(a11y) => (
        <select {...props} {...a11y}>
          {placeholder !== undefined && <option value="">{placeholder}</option>}
          {options.map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

export function TextArea({ label, hint, error, ...props }: { label: string; hint?: string; error?: string } & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <Field label={label} hint={hint} error={error} required={props.required}>
      {(a11y) => <textarea rows={3} {...props} {...a11y} />}
    </Field>
  );
}

export function Pager({ count, page, pageSize = 25, onPage }: { count: number; page: number; pageSize?: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  if (pages <= 1) return <p className="muted small">{count} {count === 1 ? "record" : "records"}</p>;
  return (
    <nav className="pager" aria-label="Pagination">
      <button type="button" className="btn btn-secondary btn-small" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </button>
      <span>
        Page {page} of {pages} · {count} records
      </span>
      <button type="button" className="btn btn-secondary btn-small" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
      </button>
    </nav>
  );
}

export const ZAMBIA_PROVINCES = [
  "Central", "Copperbelt", "Eastern", "Luapula", "Lusaka", "Muchinga", "Northern", "North-Western", "Southern", "Western",
];

export function LocationFilters({
  province,
  district,
  onChange,
}: {
  province: string;
  district: string;
  onChange: (next: { province: string; district: string }) => void;
}) {
  return (
    <>
      <SelectInput
        label="Province"
        value={province}
        placeholder="All provinces"
        options={ZAMBIA_PROVINCES.map((p) => [p, p])}
        onChange={(e) => onChange({ province: e.target.value, district })}
      />
      <TextInput label="District" value={district} placeholder="e.g. Chongwe" onChange={(e) => onChange({ province, district: e.target.value })} />
    </>
  );
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = value.length === 10 ? new Date(`${value}T00:00:00`) : new Date(value);
  return date.toLocaleDateString("en-ZM", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-ZM", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function formatKwacha(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "Not recorded";
  return `K ${Number(value).toLocaleString("en-ZM", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatQuantity(quantity: string, unit: string): string {
  return `${Number(quantity).toLocaleString("en-ZM")} ${unit}`;
}

/** Local datetime-local value for "now". */
export function nowLocalInput(): string {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

export function toIso(local: string): string {
  return new Date(local).toISOString();
}
