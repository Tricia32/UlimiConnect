# Ulimi Connect operations web

A web app for staff who coordinate produce collection, transport, delivery and cold-chain services. It uses the existing Django API, the same sign-in (password, then a one-time code) and the same roles.

It is built with React 18, Vite and TypeScript. It has no UI library and loads each page on demand, so it stays small on slow connections: the first load is about 62 KB gzipped.

## Run it locally

1. Start the backend (see [SETUP_AND_SIGN_IN.md](../SETUP_AND_SIGN_IN.md)) and apply the new migrations:

   ```sh
   cd backend
   python manage.py migrate        # applies authentication 0002 and deliveries 0001-0002
   python manage.py seed_demo_data
   python manage.py runserver 127.0.0.1:8000
   ```

2. Start the web app in another terminal:

   ```sh
   cd admin-web
   npm install
   npm run dev                     # http://localhost:5173
   ```

   The dev server forwards `/api` to `http://127.0.0.1:8000`. To use another backend, set `API_PROXY_TARGET`, for example `API_PROXY_TARGET=http://192.168.1.20:8000 npm run dev`.

3. Sign in as `admin.demo@ulimiconnect.local` with the password `UlimiConnect@2026!`. In development, any 6-digit code is accepted while `ALLOW_ANY_OTP_IN_DEBUG=1`.

### Production build

```sh
npm run build                     # writes dist/
```

Serve `dist/` from any static host. Either serve it on the same domain as the API, or set `VITE_API_BASE_URL` before building (see `.env.example`). If the app is on a different domain, add it to the backend's `CORS_ALLOWED_ORIGINS`.

## Who can use it

| User | Access |
|---|---|
| `system_admin` | Everything: create and edit requests, assign drivers, manage transporters and drivers, grant officer access |
| `camp_extension_officer` in the `operations_officers` group | Requests for farmers in their own district, and requests they created. Officers can create requests for a farmer, with the farmer's consent, record collection, upload documents and add temperature readings. They cannot assign drivers or manage the directory. |
| Everyone else | No access. The app shows a "no access" screen. |

To give an officer access, sign in as an administrator and open **Officer access**. You can also do it from the Django admin by adding the user to the `operations_officers` group. `seed_demo_data` does not do this for you.

Drivers are user accounts with the `driver` role. They sign in to the farmer app and use its Deliveries screen. Create them on the **Drivers** page with **Add driver account**, which calls the existing `auth/users/create/` endpoint and shows a temporary password once. That endpoint gives new staff-type accounts `is_staff=True`, as it does for other roles. Then fill in the driver's vehicle details, including whether it is refrigerated.

## What it does

- **Dashboard**: counts of new, assigned, in-progress and completed requests, plus anything that needs attention.
- **Delivery requests**:
  - Filter by status, location, date, farmer, driver and cold chain.
  - Create a request linked to a farmer, a buyer, and optionally a marketplace deal (a responded or completed inquiry).
  - Each request records produce, quantity, collection and delivery points, dates, transport cost and who pays.
- **Assignment and timeline**:
  - Assign or reassign a driver, then move the request through requested, assigned, collected, in transit, delivered or cancelled.
  - Every status change is written to the timeline, whoever makes it, including drivers in the farmer app and staff in Django admin.
- **POD and PRCN copies**:
  - Upload PDF, JPEG or PNG files up to 10 MB, with type, reference number, uploader and time.
  - Preview and download them.
  - Files are private and can only be downloaded with a signed-in session.
  - Uploading a PRCN requires ticking a statement that the upload is a copy only: it does not issue the PRCN or approve payment.
- **Cold chain**:
  - Set a temperature range, a storage or transport provider and a reading interval, then record readings.
  - Alerts are raised for readings out of range or overdue.
  - Every reading is labelled as self-reported and not verified. The page states that the platform does not do continuous monitoring.
- **Officer-assisted requests**: when an officer creates a request, they must record the farmer's consent (method, scope, language and statement). The farmer is sent an SMS confirmation, and its status is shown.
- **SMS**: drivers, farmers and buyers are texted at key status changes. The SMS status of each message is shown. The driver's text does not include the farmer's phone number.
- **Records**: farmers, buyers, transporters and drivers, with search and location filters.
- **Audit history**: changes to a request and its documents, from the audit log.

## API added for this app

All endpoints are under `/api/v1/operations/`. They need a signed-in operations user, as described in "Who can use it". The code is in `backend/apps/deliveries/` (`ops_*.py`, `services.py` and `permissions.py`).

| Endpoint | Purpose |
|---|---|
| `me/` | The user's access level and what they can do |
| `dashboard/` | Counts and items needing attention |
| `deliveries/` | List (with filters) and create |
| `deliveries/{id}/` | Detail and edit (only while requested or assigned) |
| `deliveries/{id}/assign/` | Assign or reassign a driver (administrators only) |
| `deliveries/{id}/transition/` | Change status, with time and reason |
| `deliveries/{id}/documents/` | List and upload POD and PRCN copies |
| `documents/{id}/download/` | Private download; add `?disposition=inline` to preview |
| `deliveries/{id}/cold-chain/` | Set range, provider and reading interval |
| `deliveries/{id}/readings/` | List and add temperature readings |
| `deliveries/{id}/consents/` | List and record the farmer's consent |
| `deliveries/{id}/audit/` | Audit history |
| `transporters/` | Transport and cold-storage providers |
| `drivers/`, `drivers/{id}/profile/` | Driver accounts and their vehicles |
| `farmers/`, `farmers/{id}/marketplace-deals/` | Farmer records and their deals that can be linked |
| `buyers/` | Buyer records |
| `officers/` | List officers and grant or remove access (administrators only) |

The existing farmer and driver endpoints at `/api/v1/deliveries/` are unchanged. The marketplace is also unchanged: linking a request to a deal only reads the deal.

## Not live yet

The app does not use mock data. The **What's live** page in the app lists the following gaps. Each needs backend work before the app can show it:

| Gap | What is missing |
|---|---|
| Continuous temperature monitoring | No logger or telemetry integration. Readings are typed in by people and labelled as not verified. |
| Official PRCN issuance | The platform stores copies only. Issuing or checking a PRCN needs an integration with the issuing authority. |
| Transport payment | Cost and payer are recorded, but no payment is made or tracked. |
| USSD delivery status | The USSD menu has no delivery options. Farmers without the app get SMS only. |
| SMS delivery receipts | The status shown is what the SMS provider accepted at send time. A handset delivery callback from Africa's Talking is not wired up. |
| Live vehicle location | No GPS tracking. |
| Production file storage | Documents are saved to `backend/private_media/` on the server's disk. For production, use a private bucket (for example R2 with signed URLs) and back it up. |

## Tests

```sh
cd admin-web
npm test                          # 19 tests: API client, sign-in, main workflows
npm run typecheck

cd ../backend
SKIP_GIS=1 pytest apps/deliveries # 36 operations tests plus the existing delivery tests
```

The web tests stub `fetch`, so no backend is needed. They cover:

- token refresh and session expiry;
- sign-in with a one-time code and the forced password change;
- creating a request;
- assigning a driver;
- recording a status change, including the cancellation reason;
- uploading a POD, and the required PRCN acknowledgement;
- adding a temperature reading;
- the "no access" screen.

The backend tests cover:

- access by role and officer district;
- the creation rules;
- each status transition;
- the timeline entries written by driver updates from the farmer app;
- document type, size and privacy checks;
- cold-chain alerts;
- directory filters;
- the dashboard;
- unchanged marketplace behaviour.
