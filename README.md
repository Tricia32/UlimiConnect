# Ulimi Connect

Ulimi Connect helps smallholder farmers in Zambia compare what they keep after transport and arrange collection before harvest. Buyers include traders, cooperatives, households, schools, small businesses and restaurants. Farmers can use the Android app or the basic-phone menu. Live SMS and USSD require a configured provider.

The product requirements are in [PRD.md](PRD.md). The original feasibility study is `Ulimi Connect Feasibility Study.pdf`.

For step-by-step startup, Android app access and demo sign-in, see [Setup and sign-in](SETUP_AND_SIGN_IN.md).

## What is in this repository

| Path | What it is |
|---|---|
| [backend/](backend/) | Django REST API, USSD and SMS, background tasks |
| [mobile/ulimi_connect/](mobile/ulimi_connect/) | Flutter app for farmers, buyers and drivers |
| [branding/](branding/) | Master SVG/PNG logos, app tiles, and brand guidelines |
| [docker-compose.yml](docker-compose.yml) | Local PostGIS, Redis and API |

The code was derived from the AgroChain platform. Its Food Reserve Agency (FRA) and Farmer Input Support Programme (FISP) features were removed: vouchers, depots, produce intake, delivery documents, vendor contracts, payment batches and official reports. The farmer registry, OTP sign-in, market prices, notifications, USSD, payments, CropGuard, FarmerScore, the WhatsApp bot and the payment ledger were kept and pointed at the marketplace.

## How the marketplace works

1. A verified farmer lists one lot, its asking price per unit, collection landmark and ready date. The app also allows an optional public meeting pin. The platform never copies farm GPS into this pin.
2. Buyers can search by crop or code, place, unit and price. Contact shares phone numbers by consent. Buyers can make a whole-lot offer with a pickup date and choose collection or delivery.
3. For delivery, registered drivers see the load, route and date. Each driver can quote one fee. The farmer compares the total after each fee. Buyer collection costs the farmer zero in this comparison.
4. Accepting a choice reserves the lot and closes competing enquiries. A selected driver quote creates an assigned delivery. Buyer collection requires no driver booking.
5. On a delivery, the driver records collection, transit and delivery. The buyer confirms receipt and the farmer confirms the sale. Both can rate the transaction. Payment remains between the parties.
6. Before receipt, either party can release a buyer pickup. A booked driver trip must first be cancelled through operations. For a new negotiation, place a fresh offer. Use the standalone transport form only for a separate trip.

See [the pilot walkthrough](PILOT.md) for the test scenario, data entry and outcome measures.

## Backend

### Quick start without a database server

This uses SQLite and replaces the location fields with plain JSON, so no GIS libraries are needed.

```sh
cd backend
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements/development.txt
cp .env.example .env            # SKIP_GIS=1 is already set
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver
```

API documentation is served at `http://localhost:8000/api/docs/`.
The generated schema is incomplete: some endpoints lack request or response
schemas, and the custom JWT authenticator is not represented. Check the views
and serializers before relying on it for an integration.

### With PostGIS

```sh
docker compose up --build
docker compose exec backend python manage.py seed_demo_data
```

Production settings (`config.settings.production`) require PostgreSQL with PostGIS, Redis, and the GDAL and GEOS libraries. The [Dockerfile](backend/Dockerfile) installs them.

### Demo accounts

`seed_demo_data` creates these accounts, all with the password `UlimiConnect@2026!`:

| Account | Role |
|---|---|
| `admin.demo@ulimiconnect.local` | System administrator |
| `moderator.demo@ulimiconnect.local` | Moderator |
| `officer.demo@ulimiconnect.local` | Extension officer |
| `buyer.demo@ulimiconnect.local` | Buyer |
| `0977000202` | Farmer, USSD PIN `1234` |
| `0977000205` | Cooperative leader, USSD PIN `1234` |

Sign-in is password then OTP. In development any OTP code is accepted while `ALLOW_ANY_OTP_IN_DEBUG=1`.

### Roles

| Role | Can do |
|---|---|
| `farmer`, `farmer_cooperative_leader` | Manage own profile, post and close listings, answer inquiries, rate buyers |
| `buyer` | Search listings, contact farmers, rate farmers, report listings |
| `camp_extension_officer` | Register and verify farmers, post listings for a farmer |
| `moderator` | Remove and restore listings, hide ratings, manage field staff in own district |
| `system_admin` | Everything, including user management and settings |

### Main endpoints

All are under `/api/v1/`.

| Area | Endpoints |
|---|---|
| Sign-in | `auth/login/`, `auth/otp/request/`, `auth/otp/verify/`, `auth/signup/otp/…`, `auth/farmer-signup/` |
| Buyers | `marketplace/buyers/signup/`, `marketplace/buyers/me/` |
| Listings | `marketplace/listings/` (search and create), `listings/mine/`, `listings/{id}/mark-sold/`, `withdraw/`, `report/`, `inquire/`, `remove/`, `restore/` |
| Inquiries | `marketplace/inquiries/`, `inquiries/{id}/respond/`, `decline/`, `cancel/`, `complete/`, `rate/` |
| Ratings | `marketplace/ratings/`, `ratings/summary/`, `ratings/{id}/hide/` |
| Moderation | `marketplace/reports/`, `reports/{id}/dismiss/` |
| Farmers | `farmers/`, `farmers/me/dashboard/`, `farmers/me/profile/`, `farmers/me/payments/`, `farmers/me/market-prices/`, `nominees/` |
| Other | `market/`, `payments/`, `cropguard/`, `analytics/`, `blockchain/`, `notifications/` |

USSD is served at `/ussd/callback/` for Africa's Talking. The farmer menu includes selling, listings, market prices, payment status, PIN management, help, offers and pickup or callback requests.

### Tests

With `SKIP_GIS=1` in `backend/.env`, the tests run on SQLite:

```sh
cd backend
pytest
```

To test against PostGIS, which needs the GDAL and GEOS libraries, run `USE_POSTGIS_DEV=1 DB_HOST=localhost DB_PASSWORD=… pytest`.

## Operations web app

[admin-web/](admin-web/README.md) is a web app for staff who coordinate collection, transport, delivery and cold chain. It covers delivery requests, driver assignment, POD and PRCN copies, temperature readings and officer-assisted requests. Its API is under `/api/v1/operations/`. See [admin-web/README.md](admin-web/README.md) for setup, access and the gaps that still need backend work.

## Mobile app

See [mobile/ulimi_connect/README.md](mobile/ulimi_connect/README.md). The app covers sign-up, the farmer profile and ID card, market prices, payments, CropGuard, FarmerScore, nominees and notifications. Choose Buyer on the sign-in screen for buyer registration and trading. Drivers use Find loads and quote in Assigned deliveries.

## Before going live

- **Africa's Talking**: create an account, set `AFRICASTALKING_*`, and register a USSD code that points at `/ussd/callback/`.
- **Firebase**: the app still carries the AgroChain Firebase configuration. Create a project for `com.ulimiconnect.farmer` and replace it. See the mobile README.
- **Translations**: the new marketplace menus include draft Bemba, Nyanja and Tonga translations. Validate them with local speakers and check remaining English fallback messages before wider rollout.
- **Secrets**: set a real `DJANGO_SECRET_KEY` and the other values in `backend/.env.example`.
