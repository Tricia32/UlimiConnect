import { Link } from "react-router-dom";
import { useResource } from "../api/hooks";
import type { Dashboard } from "../api/types";
import { useMe } from "../auth/AuthContext";
import { AlertList, AsyncBlock, formatDate, formatDateTime, StatusBadge } from "../components/ui";

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function DashboardPage() {
  const me = useMe();
  const dashboard = useResource<Dashboard>("/operations/dashboard/");
  const firstName = me.user.full_name.trim().split(/\s+/)[0] ?? "";
  const today = new Date().toLocaleDateString("en-ZM", { weekday: "long", day: "numeric", month: "long" });

  return (
    <>
      <div className="page-header">
        <div>
          <p className="eyebrow">{today} · {greeting()}{firstName ? `, ${firstName}` : ""}</p>
          <h1>Dashboard</h1>
          <p className="muted lede">
            {me.access === "officer"
              ? `Deliveries in ${me.user.district || "your district"} and requests you created.`
              : "All collection and delivery requests across the network."}
          </p>
        </div>
        <div className="actions">
          <button type="button" className="btn btn-secondary" onClick={dashboard.reload} disabled={dashboard.loading}>
            {dashboard.loading ? "Refreshing…" : "Refresh"}
          </button>
          {me.capabilities.create_requests && <Link className="btn btn-primary" to="/deliveries/new">New delivery request</Link>}
        </div>
      </div>

      <AsyncBlock resource={dashboard} label="Loading dashboard">
        {(data) => {
          const c = data.counts;
          const stages = [
            { key: "requested", label: "Awaiting a driver", value: c.requested, to: "/deliveries?status=REQUESTED" },
            { key: "assigned", label: "Driver assigned", value: c.assigned, to: "/deliveries?status=ASSIGNED" },
            { key: "collected", label: "Collected", value: c.collected, to: "/deliveries?status=COLLECTED" },
            { key: "in_transit", label: "On the road", value: c.in_transit, to: "/deliveries?status=IN_TRANSIT" },
            { key: "delivered", label: "Delivered", value: c.completed, to: "/deliveries?status=DELIVERED" },
          ];
          const flowTotal = stages.reduce((sum, s) => sum + s.value, 0);
          const hot = c.needs_attention > 0;

          return (
            <div className="dash">
              <section className="dash-kpis" aria-label="Today">
                <Link to="/deliveries?attention=true" className={`kpi kpi-attention${hot ? " is-hot" : ""}`}>
                  <span className="kpi-label">Need attention</span>
                  <span className="kpi-value">{c.needs_attention}</span>
                  <span className="kpi-foot">{hot ? "Review the flagged requests below" : "All clear for now"}</span>
                </Link>
                <Link to="/deliveries?status=REQUESTED,ASSIGNED" className="kpi">
                  <span className="kpi-label">Collections due today</span>
                  <span className="kpi-value">{data.collections_today}</span>
                  <span className="kpi-foot">Requested or assigned</span>
                </Link>
                <Link to="/deliveries?status=ASSIGNED,COLLECTED,IN_TRANSIT" className="kpi">
                  <span className="kpi-label">In progress</span>
                  <span className="kpi-value">{c.in_progress}</span>
                  <span className="kpi-foot">{c.total} requests in total{c.cancelled ? ` · ${c.cancelled} cancelled` : ""}</span>
                </Link>
              </section>

              <section className="card pipeline" aria-labelledby="pipeline-heading">
                <div className="card-header">
                  <h2 id="pipeline-heading">Delivery pipeline</h2>
                  <span className="muted small">From request to doorstep</span>
                </div>
                <div className="pipeline-bar" aria-hidden="true">
                  {stages.map((s) =>
                    s.value > 0 ? <span key={s.key} className={`seg seg-${s.key}`} style={{ flexGrow: s.value }} /> : null,
                  )}
                  {flowTotal === 0 && <span className="seg seg-empty" />}
                </div>
                <ol className="pipeline-stages">
                  {stages.map((s, i) => (
                    <li key={s.key}>
                      <Link to={s.to} className={`stage stage-${s.key}`}>
                        <span className="stage-step">{String(i + 1).padStart(2, "0")}</span>
                        <span className="stage-value">{s.value}</span>
                        <span className="stage-label">{s.label}</span>
                      </Link>
                    </li>
                  ))}
                </ol>
              </section>

              <section className="card" aria-labelledby="attention-heading">
                <div className="card-header">
                  <h2 id="attention-heading">Needs attention</h2>
                  <span className="muted small">Updated {formatDateTime(data.generated_at)}</span>
                </div>
                {data.attention.length === 0 ? (
                  <div className="empty">
                    <span className="empty-mark" aria-hidden="true">✓</span>
                    Nothing needs attention right now.
                  </div>
                ) : (
                  <div className="table-wrap flush">
                    <table className="responsive">
                      <thead>
                        <tr>
                          <th scope="col">Reference</th>
                          <th scope="col">Status</th>
                          <th scope="col">Produce and farmer</th>
                          <th scope="col">Collection</th>
                          <th scope="col">Issues</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.attention.map((item) => (
                          <tr key={item.id}>
                            <td data-label="Reference"><Link to={`/deliveries/${item.id}`}>{item.reference_code}</Link></td>
                            <td data-label="Status"><StatusBadge status={item.status} /></td>
                            <td data-label="Produce">{item.produce}<span className="muted small block">{item.farmer_name}</span></td>
                            <td data-label="Collection">{formatDate(item.preferred_date)}<span className="muted small block">{item.collection_district || "—"}</span></td>
                            <td data-label="Issues"><AlertList alerts={item.alerts} /></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          );
        }}
      </AsyncBlock>
    </>
  );
}
