/** Plain statement of what is live and what still needs backend work or partners. */
const LIVE = [
  "Delivery requests, driver assignment and the status timeline (requested, assigned, collected, in transit, delivered, cancelled).",
  "Drivers updating progress and uploading POD/PRCN photos in the Ulimi Connect app; those updates appear here.",
  "POD and PRCN copies: upload (PDF, JPEG, PNG up to 10 MB), preview, download, uploader, time and SHA-256 fingerprint.",
  "Cold-chain requirements, manually recorded temperature readings, and flags for missing or out-of-range readings.",
  "Officer-assisted requests with recorded farmer consent, and SMS confirmations to the farmer.",
  "SMS status as reported by the gateway when sending (sent, failed, or skipped when no gateway is configured).",
  "Role-based access enforced by the API, and field-level audit history.",
];

const NOT_LIVE: [string, string][] = [
  ["Continuous temperature monitoring", "No data-logger or telematics integration exists. Every reading is typed in by a person and is marked as not verified. A sensor partner and an ingestion endpoint are needed."],
  ["Official PRCN issuance", "The platform stores copies only. Issuing or verifying a PRCN needs the issuing body's process or API."],
  ["Payment for transport", "Cost and who pays are recorded for coordination. Collection, escrow or payout is not built; payment stays outside the platform."],
  ["USSD delivery status", "The farmer USSD menu has no delivery option yet. A 'My deliveries' USSD menu needs to be added."],
  ["SMS handset delivery receipts", "The gateway's delivery-report callback is not connected, so 'sent' means accepted by the gateway, not received by the phone."],
  ["Live vehicle location", "There is no GPS tracking. Location is what drivers and officers record."],
];

export default function IntegrationStatusPage() {
  return (
    <>
      <h1>What's live</h1>
      <section className="card">
        <h2>Working now, against the live API</h2>
        <ul>{LIVE.map((item) => <li key={item}>{item}</li>)}</ul>
      </section>
      <section className="card">
        <h2>Not available yet</h2>
        <p className="muted">These are not simulated anywhere in this app.</p>
        <dl className="facts">
          {NOT_LIVE.map(([title, text]) => (
            <div key={title} style={{ display: "contents" }}>
              <dt><strong>{title}</strong></dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
      </section>
    </>
  );
}
