import { useState } from "react";
import { api, query } from "../api/client";
import { useDebounced, useResource } from "../api/hooks";
import type { Officer } from "../api/types";
import { AsyncBlock, ErrorMessage, TextInput } from "../components/ui";

export default function OfficersPage() {
  const [search, setSearch] = useState("");
  const debounced = useDebounced(search);
  const officers = useResource<Officer[]>(`/operations/officers/${query({ search: debounced })}`);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<Error>();

  async function toggle(officer: Officer) {
    setPending(officer.id);
    setError(undefined);
    try {
      await api.post("/operations/officers/", { user_id: officer.id, grant: !officer.has_access });
      officers.setData((officers.data ?? []).map((o) => (o.id === officer.id ? { ...o, has_access: !o.has_access } : o)));
    } catch (err) {
      setError(err as Error);
    } finally {
      setPending(null);
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Officer access</h1>
          <p className="muted">
            Authorised extension officers can create requests for farmers in their district (with recorded consent), record collection and delivery,
            upload documents and readings. Only administrators assign drivers and edit directory records.
          </p>
        </div>
      </div>
      <form className="card filters" role="search" onSubmit={(e) => e.preventDefault()}>
        <TextInput label="Search officers" placeholder="Name, email or district" value={search} onChange={(e) => setSearch(e.target.value)} />
      </form>
      <ErrorMessage error={error} />
      <AsyncBlock resource={officers} label="Loading officers" isEmpty={(rows) => rows.length === 0} empty="No active extension officers found.">
        {(rows) => (
          <div className="table-wrap">
            <table className="responsive">
              <thead><tr><th scope="col">Officer</th><th scope="col">District</th><th scope="col">Operations access</th></tr></thead>
              <tbody>
                {rows.map((o) => (
                  <tr key={o.id}>
                    <td data-label="Officer">{o.full_name}<span className="muted small block">{o.email}</span></td>
                    <td data-label="District">{o.district || <span className="flag flag-warning">No district: will only see their own requests</span>}</td>
                    <td data-label="Access">
                      <button
                        type="button"
                        className={`btn btn-small ${o.has_access ? "btn-danger" : "btn-secondary"}`}
                        aria-pressed={o.has_access}
                        disabled={pending === o.id}
                        onClick={() => void toggle(o)}
                      >
                        {pending === o.id ? "Saving…" : o.has_access ? "Revoke access" : "Grant access"}
                        <span className="sr-only"> for {o.full_name}</span>
                      </button>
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
