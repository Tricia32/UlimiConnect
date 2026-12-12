import type { BuyerRecord } from "../api/types";
import { AsyncBlock, LocationFilters, Pager, TextInput } from "../components/ui";
import { useDirectory } from "../components/useDirectory";

export default function BuyersPage() {
  const dir = useDirectory<BuyerRecord>("/operations/buyers/");
  return (
    <>
      <div className="page-header">
        <div>
          <h1>Buyers</h1>
          <p className="muted">Buyers register themselves in the app. This list is read-only.</p>
        </div>
      </div>
      <form className="card filters" role="search" aria-label="Filter buyers" onSubmit={(e) => e.preventDefault()}>
        <TextInput label="Search" placeholder="Business or person name, phone or area" value={dir.search} onChange={(e) => dir.setSearch(e.target.value)} />
        <LocationFilters {...dir.location} onChange={dir.setLocation} />
      </form>
      <AsyncBlock resource={dir.resource} label="Loading buyers" isEmpty={(p) => p.results.length === 0} empty="No buyers match.">
        {(p) => (
          <>
            <div className="table-wrap">
              <table className="responsive">
                <thead><tr><th scope="col">Buyer</th><th scope="col">Type</th><th scope="col">Phone</th><th scope="col">Location</th></tr></thead>
                <tbody>
                  {p.results.map((b) => (
                    <tr key={b.id}>
                      <td data-label="Buyer">{b.display_name}{b.display_name !== b.full_name && <span className="muted small block">{b.full_name}</span>}</td>
                      <td data-label="Type">{b.buyer_type_label}</td>
                      <td data-label="Phone">{b.phone_number}</td>
                      <td data-label="Location">{[b.area, b.district_text].filter(Boolean).join(", ") || "—"}<span className="muted small block">{b.province}</span></td>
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
