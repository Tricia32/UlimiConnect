import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { query } from "../api/client";
import { useDebounced, useResource } from "../api/hooks";
import { STATUS_LABELS, type DeliveryRow, type Page } from "../api/types";
import { useMe } from "../auth/AuthContext";
import { AlertList, AsyncBlock, formatDate, formatQuantity, LocationFilters, Pager, SelectInput, StatusBadge, TextInput } from "../components/ui";

const STATUS_OPTIONS: [string, string][] = [
  ...Object.entries(STATUS_LABELS),
  ["ASSIGNED,COLLECTED,IN_TRANSIT", "In progress (assigned, collected or in transit)"],
  ["REQUESTED,ASSIGNED", "Not yet collected"],
];

export default function DeliveriesPage() {
  const me = useMe();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("search") ?? "");
  const debounced = useDebounced(search);
  const filters = {
    status: params.get("status") ?? "",
    province: params.get("province") ?? "",
    district: params.get("district") ?? "",
    date_from: params.get("date_from") ?? "",
    date_to: params.get("date_to") ?? "",
    cold_chain: params.get("cold_chain") ?? "",
    attention: params.get("attention") ?? "",
    page: Number(params.get("page") ?? 1),
  };
  const deliveries = useResource<Page<DeliveryRow>>(`/operations/deliveries/${query({ ...filters, search: debounced })}`);

  function update(next: Partial<Record<keyof typeof filters, string>>) {
    const merged = new URLSearchParams(params);
    for (const [key, value] of Object.entries({ ...next, page: next.page ?? "" })) {
      if (value) merged.set(key, String(value));
      else merged.delete(key);
    }
    setParams(merged, { replace: true });
  }

  return (
    <>
      <div className="page-header">
        <h1>Deliveries</h1>
        {me.capabilities.create_requests && <Link className="btn btn-primary" to="/deliveries/new">New delivery request</Link>}
      </div>

      <form className="card filters" role="search" aria-label="Filter deliveries" onSubmit={(e) => e.preventDefault()}>
        <TextInput label="Search" placeholder="Reference, produce, farmer, buyer or driver" value={search} onChange={(e) => setSearch(e.target.value)} />
        <SelectInput label="Status" value={filters.status} placeholder="Any status" options={STATUS_OPTIONS} onChange={(e) => update({ status: e.target.value })} />
        <LocationFilters province={filters.province} district={filters.district} onChange={(loc) => update(loc)} />
        <TextInput label="Collection from" type="date" value={filters.date_from} onChange={(e) => update({ date_from: e.target.value })} />
        <TextInput label="Collection to" type="date" value={filters.date_to} onChange={(e) => update({ date_to: e.target.value })} />
        <div className="field">
          <label className="check"><input type="checkbox" checked={filters.cold_chain === "true"} onChange={(e) => update({ cold_chain: e.target.checked ? "true" : "" })} /> Cold chain only</label>
          <label className="check"><input type="checkbox" checked={filters.attention === "true"} onChange={(e) => update({ attention: e.target.checked ? "true" : "" })} /> Needs attention only</label>
        </div>
      </form>

      <AsyncBlock
        resource={deliveries}
        label="Loading deliveries"
        isEmpty={(page) => page.results.length === 0}
        empty="No deliveries match these filters."
      >
        {(page) => (
          <>
            <div className="table-wrap">
              <table className="responsive">
                <caption className="sr-only">Delivery requests</caption>
                <thead>
                  <tr>
                    <th scope="col">Reference</th>
                    <th scope="col">Status</th>
                    <th scope="col">Produce</th>
                    <th scope="col">Farmer → recipient</th>
                    <th scope="col">Route</th>
                    <th scope="col">Collection</th>
                    <th scope="col">Driver</th>
                    <th scope="col">Issues</th>
                  </tr>
                </thead>
                <tbody>
                  {page.results.map((d) => (
                    <tr key={d.id}>
                      <td data-label="Reference">
                        <Link to={`/deliveries/${d.id}`}>{d.reference_code}</Link>
                        {d.cold_chain_required && <span className="tag block" title="Cold chain required">Cold chain</span>}
                      </td>
                      <td data-label="Status"><StatusBadge status={d.status} /></td>
                      <td data-label="Produce">{d.produce}<span className="muted small block">{formatQuantity(d.quantity, d.unit)}</span></td>
                      <td data-label="Parties">{d.farmer_name}<span className="muted small block">→ {d.recipient ?? "Recipient not set"}</span></td>
                      <td data-label="Route">{d.collection_district || d.pickup}<span className="muted small block">→ {d.delivery_district || d.destination}</span></td>
                      <td data-label="Collection">{formatDate(d.preferred_date)}</td>
                      <td data-label="Driver">{d.driver_name ?? <span className="muted">Unassigned</span>}</td>
                      <td data-label="Issues"><AlertList alerts={d.alerts} compact /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager count={page.count} page={filters.page} onPage={(p) => update({ page: String(p) })} />
          </>
        )}
      </AsyncBlock>
    </>
  );
}
