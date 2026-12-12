# UlimiConnect admin web app brief

Build a responsive administration web application for UlimiConnect, a Zambian smallholder-farmer marketplace. Farmers connect with buyers through an Android app, USSD, SMS and extension officers. Add an operations workspace for coordinating produce collection, transport, delivery and cold-chain services.

Inspect the existing Django API and authentication before implementation. Integrate real endpoints where available and identify missing endpoints explicitly; do not present mock data as live functionality. Maintain existing marketplace behaviour and match UlimiConnect's brand.

The application should support:

- A dashboard for delivery requests, assignments, deliveries in progress, completed deliveries and items requiring attention.
- Farmer, buyer, transporter and driver records, with search and location filters.
- Delivery requests linked where possible to a farmer, buyer and marketplace transaction, recording produce, quantity, collection and delivery locations, preferred dates, transport cost and who pays.
- Driver assignments and an auditable timeline of requested, assigned, collected, in-transit, delivered and cancelled states.
- POD and PRCN records linked to deliveries: authorised upload, preview and download, document type, reference, uploader and time. A PRCN is a Produce Receipt and Certification Note. An uploaded copy does not establish official issuance or payment approval.
- Optional cold-chain information: required temperature range, storage or transport provider, recorded temperature readings and attention flags for missing or out-of-range readings. Do not imply continuous monitoring when readings are manually entered.
- Officer-assisted actions that record the officer and farmer consent, with SMS and USSD status information where supported.
- Server-enforced role-based permissions, audit history, accessible forms, useful loading and error states and a low-bandwidth responsive interface.

Provide setup instructions and meaningful tests of the main workflows. Document any backend work, external integrations and operational partnerships still required.
