import { useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useResource } from "../api/hooks";
import { STATUS_LABELS, STATUS_ORDER, type DeliveryDetail } from "../api/types";
import { useMe } from "../auth/AuthContext";
import {
  AlertList,
  AsyncBlock,
  formatDate,
  formatDateTime,
  formatKwacha,
  formatQuantity,
  StatusBadge,
} from "../components/ui";
import {
  AssignPanel,
  AuditPanel,
  ColdChainPanel,
  ConsentPanel,
  DocumentsPanel,
  SmsPanel,
  StatusPanel,
  TimelinePanel,
} from "../components/deliveryPanels";

const TABS = ["Timeline", "Documents", "Cold chain", "Consent and SMS", "Audit history"] as const;
type Tab = (typeof TABS)[number];

export default function DeliveryDetailPage() {
  const { id } = useParams();
  const location = useLocation();
  const resource = useResource<DeliveryDetail>(`/operations/deliveries/${id}/`);
  const [tab, setTab] = useState<Tab>("Timeline");
  const created = (location.state as { created?: boolean } | null)?.created;

  return (
    <>
      <p><Link to="/deliveries">← All deliveries</Link></p>
      <AsyncBlock resource={resource} label="Loading delivery">
        {(d) => (
          <DeliveryView delivery={d} onChange={resource.setData} reload={resource.reload} tab={tab} setTab={setTab} created={created} />
        )}
      </AsyncBlock>
    </>
  );
}

function DeliveryView({
  delivery: d,
  onChange,
  reload,
  tab,
  setTab,
  created,
}: {
  delivery: DeliveryDetail;
  onChange: (d: DeliveryDetail) => void;
  reload: () => void;
  tab: Tab;
  setTab: (t: Tab) => void;
  created?: boolean;
}) {
  const me = useMe();
  const currentIndex = STATUS_ORDER.indexOf(d.status);
  return (
    <>
      <div className="page-header">
        <div>
          <h1>
            {d.reference_code} <StatusBadge status={d.status} />
          </h1>
          <p className="muted">
            {formatQuantity(d.quantity, d.unit)} {d.produce} · {d.channel_label}
            {d.created_by_name ? ` · created by ${d.created_by_name}` : ""} · {formatDateTime(d.created_at)}
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={reload}>Refresh</button>
      </div>
      {created && <div className="notice notice-success" role="status">Delivery request created.</div>}
      <AlertList alerts={d.alerts} />

      {d.status === "CANCELLED" ? (
        <div className="notice notice-warning">
          Cancelled {formatDateTime(d.cancelled_at)}. Reason: {d.cancellation_reason || "not recorded"}
        </div>
      ) : (
        <ol className="stepper" aria-label="Delivery progress">
          {STATUS_ORDER.map((s, i) => (
            <li key={s} className={i < currentIndex ? "done" : i === currentIndex ? "current" : ""} aria-current={i === currentIndex ? "step" : undefined}>
              {STATUS_LABELS[s]}
            </li>
          ))}
        </ol>
      )}

      <div className="grid grid-2">
        <section className="card" aria-labelledby="parties-heading">
          <h2 id="parties-heading">Parties</h2>
          <dl className="facts">
            <dt>Farmer</dt>
            <dd>{d.farmer_name}<span className="muted small block">{d.farmer_phone}</span></dd>
            <dt>Recipient</dt>
            <dd>
              {d.recipient ?? "Not set"}
              {d.recipient_phone && <span className="muted small block">{d.recipient_phone}</span>}
              {d.inquiry_summary && (
                <span className="small block">Marketplace deal on listing {d.inquiry_summary.listing_reference} ({d.inquiry_summary.status.toLowerCase()})</span>
              )}
            </dd>
            <dt>Driver</dt>
            <dd>
              {d.driver_name ?? <span className="muted">Not assigned</span>}
              {d.driver_phone && <span className="muted small block">{d.driver_phone}</span>}
              {d.vehicle && (
                <span className="small block">
                  {d.vehicle.registration} {d.vehicle.description}
                  {d.vehicle.has_refrigeration ? " · refrigerated" : ""}
                </span>
              )}
              {d.transporter_name && <span className="small block">{d.transporter_name}</span>}
            </dd>
          </dl>
        </section>
        <section className="card" aria-labelledby="route-heading">
          <h2 id="route-heading">Route, dates and cost</h2>
          <dl className="facts">
            <dt>Collect from</dt>
            <dd>{d.pickup}<span className="muted small block">{[d.collection_district, d.collection_province].filter(Boolean).join(", ")}</span></dd>
            <dt>Deliver to</dt>
            <dd>{d.destination}<span className="muted small block">{[d.delivery_district, d.delivery_province].filter(Boolean).join(", ")}</span></dd>
            <dt>Collection</dt>
            <dd>{formatDate(d.preferred_date)}</dd>
            <dt>Delivery</dt>
            <dd>{formatDate(d.requested_delivery_date)}</dd>
            <dt>Transport cost</dt>
            <dd>{formatKwacha(d.transport_cost_zmw)}<span className="muted small block">Paid by: {d.cost_payer_label}. Settled outside the platform.</span></dd>
          </dl>
          {d.notes && <p className="small"><strong>Notes:</strong> {d.notes}</p>}
        </section>
      </div>

      {(d.can_assign || d.allowed_transitions.length > 0) && (
        <section className="card" aria-labelledby="actions-heading">
          <h2 id="actions-heading">Update this delivery</h2>
          <div className="grid grid-2">
            {d.can_assign && me.capabilities.assign_drivers && <AssignPanel delivery={d} onChange={onChange} />}
            {d.allowed_transitions.length > 0 && <StatusPanel delivery={d} onChange={onChange} />}
          </div>
        </section>
      )}

      <div className="tabs" role="tablist" aria-label="Delivery records">
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            id={`tab-${name}`}
            aria-selected={tab === name}
            aria-controls={`panel-${name}`}
            onClick={() => setTab(name)}
          >
            {name}
            {name === "Documents" && d.documents.length > 0 ? ` (${d.documents.length})` : ""}
          </button>
        ))}
      </div>
      <section role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="card">
        {tab === "Timeline" && <TimelinePanel delivery={d} />}
        {tab === "Documents" && <DocumentsPanel delivery={d} onUploaded={reload} />}
        {tab === "Cold chain" && <ColdChainPanel delivery={d} onChange={onChange} reload={reload} />}
        {tab === "Consent and SMS" && (
          <>
            <ConsentPanel delivery={d} onRecorded={reload} />
            <SmsPanel delivery={d} />
          </>
        )}
        {tab === "Audit history" && <AuditPanel deliveryId={d.id} />}
      </section>
    </>
  );
}
