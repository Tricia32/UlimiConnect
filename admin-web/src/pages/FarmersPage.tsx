import { Link } from "react-router-dom";
import type { FarmerRecord } from "../api/types";
import { useMe } from "../auth/AuthContext";
import { AsyncBlock, LocationFilters, Pager, TextInput } from "../components/ui";
import { useDirectory } from "../components/useDirectory";

export default function FarmersPage() {
  const me = useMe();
  const dir = useDirectory<FarmerRecord>("/operations/farmers/");
  return (
    <>
      <div className="page-header">
        <div>
          <h1>Farmers</h1>
          <p className="muted">
            {me.access === "officer" ? `Farmers in ${me.user.district || "your district"}. ` : ""}
            Registration and verification stay in the existing farmer tools; this list is for arranging deliveries.
          </p>
        </div>
      </div>
      <form className="card filters" role="search" aria-label="Filter farmers" onSubmit={(e) => e.preventDefault()}>
        <TextInput label="Search" placeholder="Name, NRC, phone, farmer ID or village" value={dir.search} onChange={(e) => dir.setSearch(e.target.value)} />
        <LocationFilters {...dir.location} onChange={dir.setLocation} />
      </form>
      <AsyncBlock resource={dir.resource} label="Loading farmers" isEmpty={(p) => p.results.length === 0} empty="No farmers match.">
        {(p) => (
          <>
            <div className="table-wrap">
              <table className="responsive">
                <thead><tr><th scope="col">Farmer</th><th scope="col">Phone</th><th scope="col">Location</th><th scope="col">Crop</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {p.results.map((f) => (
                    <tr key={f.id}>
                      <td data-label="Farmer">{f.full_name}<span className="muted small block">{f.farmer_id}</span></td>
                      <td data-label="Phone">{f.phone_number}</td>
                      <td data-label="Location">{[f.village, f.camp, f.district].filter(Boolean).join(", ")}<span className="muted small block">{f.province}</span></td>
                      <td data-label="Crop">{f.primary_crop || "—"}</td>
                      <td data-label="Status">{f.is_verified ? "Verified" : <span className="flag flag-warning">Not verified</span>}</td>
                      <td data-label=""><Link to={`/deliveries?search=${encodeURIComponent(f.full_name)}`}>Deliveries</Link></td>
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
