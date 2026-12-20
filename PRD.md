# Ulimi Connect: Product Requirements Document

| | |
|---|---|
| **Status** | Draft v0.3 |
| **Date** | 20 December 2026 |
| **Sources** | *Ulimi Connect Feasibility Study* (Patricia Mwansa, Zambia University College of Technology); the AgroChain codebase and PRD, from which this system is derived |
| **Stage** | Cohort prototype |

**Current scope.** The prototype connects produce listings, buyer offers and collection. The initial Nchelenge agricultural officer response (16 December 2026) informed these changes. Farmers and trading partners still need to validate the approach in the pilot area. See [pilot walkthrough](PILOT.md).

**How to read the requirement tables.**

- **Priority**: MUST is needed for the first version, SHOULD follows once the core works, COULD is later.
- **Status**: *Built* means implemented in the backend and covered by tests. *API only* means the backend is built and there is no app screen yet. *Not built* means no work has started.

---

## 1. Product vision

### 1.1 Vision statement

Farmers should be able to compare prices and trading partners, see what they will earn after transport and agree on collection before harvesting. Traders can provide bulk purchasing and collection alongside other buyers.

### 1.2 Goal for the cohort period

Test whether farmers can make an informed sale and arrange collection. The platform records prices and transport fees. The parties settle payment independently.

### 1.3 Scope of the first version

| Dimension | First version |
|---|---|
| Geography | Farmers and buyers in and around Lusaka |
| Farmers | A small group, onboarded through cooperatives, extension officers and community groups |
| Channels | Android app for farmers, buyers and drivers, farmer USSD, SMS and a staff operations website |
| Languages | English, with Bemba and Nyanja for existing menus |
| Money | None handled by the platform |

## 2. Users and personas

| Role | Who they are | What they need | Channel |
|---|---|---|---|
| **Farmer (smartphone)** | Smallholder with an Android phone and some data | List produce quickly, be found, be contacted | App |
| **Farmer (basic phone)** | Smallholder with a basic phone, or with poor or no internet | The same, through menus and SMS | USSD, SMS |
| **Cooperative leader** | A farmer who also represents a cooperative | See members and group activity | App |
| **Buyer** | Trader, cooperative, household, school, business or restaurant | Find produce and make an offer | Android |
| **Driver** | Transport provider | Quote a fee and fulfil an agreed trip | Android |
| **Extension officer** | Camp extension officer or community group lead | Register farmers, vouch for them, list on their behalf | API today |
| **Moderator** | Project team member, scoped to a district | Take down fake listings and ratings | API today |
| **System administrator** | Project lead | Manage users and settings | API today |

### 2.1 Primary persona: the smallholder farmer

- Farms a few hectares; sells surplus maize, vegetables and legumes.
- Usually sells to a middleman at whatever price is offered, because finding another buyer in time is hard.
- Owns a basic phone or an entry-level Android phone. Data is expensive and coverage is uneven.
- More comfortable in Bemba or Nyanja than in English.
- Cautious about a new platform until someone they trust uses it.

**Design consequences.** Every core farmer action must work over USSD. Contact with buyers must work by ordinary call or SMS. Onboarding goes through people the farmer already trusts.

## 3. Problem statement

| # | Problem | Who it hurts | Severity |
|---|---|---|---|
| P1 | Farmers have little choice when only one buyer can collect | Farmer | Critical |
| P2 | Uncertain collection makes it hard to plan harvests | Farmer | Critical |
| P3 | Farmers have little visibility into market prices | Farmer | High |
| P4 | Headline prices can hide transport costs and incompatible units | Farmer and buyer | High |
| P5 | Farmers and buyers need to assess unfamiliar trading partners | Both | High |
| P6 | Carrying produce, poor connectivity or complex menus can prevent participation | Farmer | High |

Demand for a platform that addresses these is still an assumption. User research must confirm it (see section 12 and section 17).

## 4. Solution overview

### 4.1 Core flow

1. A verified farmer lists one lot, its asking price per unit, collection landmark and ready date. The app also allows an optional public meeting pin. The platform never copies farm GPS into this pin.
2. Buyers can search by crop or code, place, unit and price. Contact shares phone numbers by consent. Buyers can make a whole-lot offer with a pickup date and choose collection or delivery.
3. For delivery, registered drivers see the load, route and date. Each driver can quote one fee. The farmer compares the total after each fee. Buyer collection costs the farmer zero in this comparison.
4. Accepting a choice reserves the lot and closes competing enquiries. A selected driver quote creates an assigned delivery. Buyer collection requires no driver booking.
5. On a delivery, the driver records collection, transit and delivery. The buyer confirms receipt and the farmer confirms the sale. Both can rate the transaction. Payment remains between the parties.
6. Before receipt, either party can release a buyer pickup. A booked driver trip must first be cancelled through operations. For a new negotiation, place a fresh offer. Use the standalone transport form only for a separate trip.

### 4.2 Modules

| Module | Purpose | Problems addressed |
|---|---|---|
| Accounts and consent | Phone-based sign-up with OTP; consent to sharing contact details | P5 |
| Farmer registry | Farmer profile, location, verification by an extension officer | P5 |
| Listings | Post, edit and close produce listings | P1, P2 |
| Search | Find listings by produce, place, unit and price | P2, P4 |
| Contact | Put buyer and farmer in touch by phone | P1, P2, P4 |
| Trust and moderation | Ratings after a confirmed deal; reports; takedown | P5 |
| Market prices | Reference and open-market prices; price alerts | P3 |
| USSD and SMS | The farmer flow on a basic phone | P2 |

### 4.3 Offers and collection

| ID | Requirement | How to verify |
|---|---|---|
| OFF-001 | Compare whole-lot offers by amount remaining after the selected transport fee | Use the two offers in the pilot walkthrough |
| OFF-002 | Only an available driver can submit a fee for a delivery request. Driver listings omit buyers’ bids and phone numbers | Compare the driver feed with the farmer view |
| OFF-003 | Acceptance reserves the lot, closes rival offers and assigns the selected driver once | Retry acceptance and inspect the operations timeline |
| OFF-004 | The buyer confirms receipt before the seller closes a priced sale | Try premature confirmation, then complete both steps |
| OFF-005 | Keep weights and local volumes separate | K5/kg and K250/50 kg are equal. A meda stays separate |

### 4.4 Supporting modules carried over from AgroChain

These were kept at the project owner's request. None is required for the first version.

| Module | What it does | Status |
|---|---|---|
| FarmerScore | A 0 to 100 score from listing consistency, completed sales, buyer ratings, payments received and profile completeness | Built |
| CropGuard | Crop disease detection from a photo, with treatment advice | Built |
| Mobile money payments | Lipila collections and disbursements, optionally linked to a listing | Built, unused in version one |
| Payment ledger | Tamper-evident record of completed payments | Built, unused in version one |
| WhatsApp bot | A farmer's open listings and commodity prices by chat | Built |
| Yield prediction | Seasonal yield estimate per farmer | Built |

### 4.5 Channels

| Channel | Users | Status |
|---|---|---|
| Farmer mobile app | Farmers, cooperative leaders | Listings, comparison, prices, pickup and sale confirmation |
| USSD menu | Farmers on any phone | Built |
| SMS | Farmers and buyers (notifications, contact) | Built |
| Buyer mode in Flutter | Buyers, traders, cooperatives | Registration, search, offers, receipt and ratings |
| Staff console | Officers, moderators and administrators | Operations web for transport and Django admin for moderation |

## 5. Functional requirements

### 5.1 Accounts and consent

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| ACC-001 | A user signs up with a phone number verified by a one-time code sent by SMS | Farmer, Buyer | MUST | Built |
| ACC-002 | Sign-in uses password then one-time code; farmers use their registered phone number | All | MUST | Built |
| ACC-003 | Buyer registration includes traders, cooperatives and existing buyer types | Buyer | MUST | Built |
| ACC-004 | A buyer cannot register without accepting the platform terms, which state that the platform connects people and that deals are made between them. The time of acceptance is stored | Buyer | MUST | Built |
| ACC-005 | A buyer cannot register without agreeing that their phone number is shared with farmers they contact. The time is stored | Buyer | MUST | Built |
| ACC-006 | A farmer cannot post a listing without agreeing that their phone number is shared with buyers who enquire. The time is stored on each listing | Farmer | MUST | Built |
| ACC-007 | A farmer accepts the platform terms at sign-up, and the time is stored | Farmer | MUST | Not built |
| ACC-008 | The same phone number identifies a farmer in the app and on USSD | Farmer | MUST | Built |
| ACC-009 | An account locks after repeated failed sign-ins | All | MUST | Built |

### 5.2 Farmer registry and verification

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| FRM-001 | A farmer profile records name, NRC, phone, location (province, district, camp, village), crops and farm size | Farmer, Officer | MUST | Built |
| FRM-002 | NRC format is validated and duplicates are refused before a farmer is saved | System | MUST | Built |
| FRM-003 | A farmer can self-register in the app, or be registered by an extension officer | Farmer, Officer | MUST | Built |
| FRM-004 | An extension officer or moderator verifies a farmer. This is the platform's basic verification | Officer, Moderator | MUST | Built |
| FRM-005 | Officers and moderators can only verify farmers in their own district | System | MUST | Built |
| FRM-006 | Only a verified farmer can post listings | System | MUST | Built |
| FRM-007 | On verification the farmer receives an SMS with a USSD PIN | System | MUST | Built |
| FRM-008 | A farmer can name up to two nominees who may hand over produce or collect payment for them | Farmer | COULD | Built |

### 5.3 Listings

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| LST-001 | A farmer creates a listing with produce, quantity, unit and asking price per unit | Farmer | MUST | Built |
| LST-002 | Units include meda (5 L), kg, 25 kg bag, 50 kg bag, tonne, crate, bunch and each | Farmer | MUST | Built |
| LST-003 | Listing location is copied from the farmer's profile; the farmer may add a collection note | System | MUST | Built |
| LST-004 | Each listing has a short reference code that can be read out over the phone | System | MUST | Built |
| LST-005 | Edit active listings after declining open priced offers | Farmer | MUST | Built |
| LST-006 | A farmer can mark a listing sold or withdraw it | Farmer | MUST | Built |
| LST-007 | A listing closes automatically 30 days after posting | System | SHOULD | Built |
| LST-008 | An extension officer can post a listing on behalf of a farmer | Officer | SHOULD | API only |
| LST-009 | A farmer has at most 20 open listings | System | SHOULD | Built |
| LST-010 | A listing can carry a photo | Farmer | COULD | Not built |

### 5.4 Search

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| SRC-001 | A buyer searches open listings by text | Buyer | MUST | Built |
| SRC-002 | Filter by crop text, district, province, unit and price range | Buyer | MUST | Built |
| SRC-003 | Sold, withdrawn, expired and removed listings never appear in search | System | MUST | Built |
| SRC-004 | Search results show the seller's first name and last initial, verified status, cooperative and rating, and never the phone number | System | MUST | Built |
| SRC-005 | A buyer can look up a listing by its reference code | Buyer | SHOULD | Built |
| SRC-006 | A buyer can search by distance from their location | Buyer | COULD | Not built |

### 5.5 Contact

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| CON-001 | Exchange numbers or make an offer for the full quantity with an optional message | Buyer | MUST | Built |
| CON-002 | The farmer receives an SMS with the buyer's name, phone number and the listing reference, so contact works on a basic phone | System | MUST | Built |
| CON-003 | The buyer sees the farmer's name and phone number only after contacting them | System | MUST | Built |
| CON-004 | A failed SMS does not block the contact; the inquiry is still recorded | System | MUST | Built |
| CON-005 | A buyer contacting the same listing twice does not trigger a second SMS | System | MUST | Built |
| CON-006 | Farmer and buyer each see their own inquiries; nobody else can | System | MUST | Built |
| CON-007 | The farmer can mark an inquiry as responded, declined or completed; the buyer can cancel | Farmer, Buyer | SHOULD | Built |

### 5.6 Trust and moderation

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| TRU-001 | Farmer and buyer can rate each other from 1 to 5, with a comment | Farmer, Buyer | SHOULD | Built |
| TRU-002 | A rating is only possible after the farmer confirms that the deal happened, and only once per deal per person | System | SHOULD | Built |
| TRU-003 | Any signed-in user can report a listing as fake, unavailable, wrongly priced or offensive | All | MUST | Built |
| TRU-004 | A moderator sees a queue of reported listings | Moderator | MUST | API only |
| TRU-005 | A moderator removes a listing with a stated reason; the farmer is told the reason by SMS | Moderator | MUST | Built |
| TRU-006 | A moderator can restore a listing and dismiss a report | Moderator | SHOULD | API only |
| TRU-007 | A moderator can hide a rating; hidden ratings leave the average | Moderator | SHOULD | Built |
| TRU-008 | Listing creation, removal, reports and ratings each write an audit event to the server log | System | MUST | Built |

### 5.7 USSD and SMS

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| USD-001 | A farmer signs in on USSD with a registered phone number and a four-digit PIN; three wrong PINs lock the account | Farmer | MUST | Built |
| USD-002 | A farmer posts a listing on USSD in five steps: produce, quantity, unit, price, confirm | Farmer | MUST | Built |
| USD-003 | The confirmation step states that buyers will get the farmer's phone number | System | MUST | Built |
| USD-004 | A farmer sees open listings with the number of interested buyers, and can mark one sold or remove it | Farmer | MUST | Built |
| USD-005 | A farmer checks market prices on USSD | Farmer | SHOULD | Built |
| USD-006 | USSD menus are available in English, Bemba, Nyanja and Tonga | Farmer | SHOULD | Sign-in and PIN menus built. New marketplace menus include draft Bemba, Nyanja and Tonga. Local review and translation of remaining fallback messages pending |
| USD-007 | A buyer can search and contact over USSD | Buyer | COULD | Not built |

### 5.8 Market prices

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| PRC-001 | Show dated local observations and separate exchange quotes. Verify live refresh before rollout | Farmer | SHOULD | Built |
| PRC-002 | An administrator records prices by location, source, date and unit | Admin | SHOULD | Django admin |
| PRC-003 | Farmers growing a commodity receive an SMS when the market price moves far from the reference price | System | COULD | Built |
| PRC-004 | Prices cover vegetables and other produce commonly listed, not only grains | Farmer | SHOULD | Not built |
| PRC-005 | Average listing prices on the platform feed the price view | System | COULD | Not built |

### 5.9 Administration

| ID | Requirement | Role | Priority | Status |
|---|---|---|---|---|
| ADM-001 | An administrator creates staff accounts; a moderator creates extension officers and cooperative leaders in their own district | Admin, Moderator | MUST | API only |
| ADM-002 | A user's role cannot be changed after creation | System | MUST | Built |
| ADM-003 | An administrator sees totals for farmers, open listings and open reports | Admin | SHOULD | API only |
| ADM-004 | An administrator can read and export the audit log | Admin | SHOULD | API only |

## 6. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-001 | **Light app.** The app must stay small and use little data | To be set after measuring the current build |
| NFR-002 | **Works without internet.** Every MUST farmer action is available on USSD | Menus for posting, closing, prices, offers and pickup requests. Carrier test pending |
| NFR-003 | **USSD screen length.** Each USSD screen fits in 182 characters | To be verified on a real handset |
| NFR-004 | **Low cost.** Open-source tools; running costs limited to hosting, SMS and USSD | Costs not yet quoted |
| NFR-005 | **Simple to use.** A farmer unfamiliar with apps can post a listing unaided | To be tested with users |
| NFR-006 | **Language.** English plus at least one of Bemba or Nyanja across app and USSD | Partly met; see USD-006 |
| NFR-007 | **Data protection.** Personal data is handled in line with Zambia's data protection requirements | Obligations to be confirmed; see section 17 |
| NFR-008 | **Auditability.** Sign-ins, verification, moderation and payments are logged | Met |

## 7. Role and access matrix

Permissions are enforced on the server by role.

| Action | Farmer | Buyer | Officer | Moderator | Admin |
|---|:-:|:-:|:-:|:-:|:-:|
| Search and view open listings | Yes | Yes | Yes | Yes | Yes |
| Post a listing | Own | No | For a farmer | For a farmer | For a farmer |
| Edit, sell or withdraw a listing | Own | No | Ones they posted | Yes | Yes |
| Contact a farmer about a listing | No | Yes | No | No | No |
| See an inquiry | Own listings | Own | No | Yes | Yes |
| Confirm a deal as completed | Own listings | No | No | No | No |
| Rate after a completed deal | Yes | Yes | No | No | No |
| Report a listing | Yes, not own | Yes | Yes | Yes | Yes |
| Remove or restore a listing | No | No | No | Yes | Yes |
| Hide a rating | No | No | No | Yes | Yes |
| Register a farmer | Self | No | Yes | Yes | Yes |
| Verify or reject a farmer | No | No | Own district | Own district | Yes |
| Create staff accounts | No | No | No | Own district, field staff | Yes |
| Change settings, read the audit log | No | No | No | No | Yes |

## 8. System architecture

### 8.1 Decision: one Django application, split into modules

The feasibility study proposed React Native, Node.js and Express. The system instead reuses the AgroChain codebase: Django for the backend and Flutter for the app. The reason is that farmer registration, OTP sign-in, USSD, SMS, market prices and three local languages already existed and worked there. PostgreSQL and Africa's Talking are unchanged from the study.

### 8.2 Backend modules

| Module | Responsibility |
|---|---|
| `authentication` | Users, roles, OTP, sign-in, staff management |
| `farmers` | Farmer profiles, locations, cooperatives, verification, nominees |
| `marketplace` | Buyers, listings, inquiries, ratings, reports |
| `ussd` | The farmer USSD menu |
| `market_prices` | Price records, comparison, alerts |
| `notifications` | SMS, email and push, with a log of each message |
| `payments` | Mobile money, optional and unused in version one |
| `analytics` | FarmerScore and yield prediction |
| `cropguard` | Crop disease reports and advice |
| `agrobot` | WhatsApp bot and a short phone-number-based USSD lookup |
| `blockchain` | Payment ledger |

### 8.3 Deployment

Not yet decided. The backend needs PostgreSQL with PostGIS, Redis, and a worker for background tasks. A container image and a local compose file exist. Deployment is one of the three areas where mentor support is needed.

## 9. Technology stack

| Layer | Choice |
|---|---|
| Mobile app | Flutter |
| Backend | Python, Django, Django REST Framework |
| Database | PostgreSQL with PostGIS |
| Background tasks and cache | Celery, Redis |
| SMS and USSD | Africa's Talking |
| Mobile money (later) | Lipila |
| Photo storage | Cloudflare R2 |

## 10. Security and privacy requirements

| ID | Requirement | Status |
|---|---|---|
| SEC-001 | A farmer's phone number is never shown in listings or search; it is released only to a buyer who opens an inquiry | Built |
| SEC-002 | A buyer's phone number is released only to farmers they contact | Built |
| SEC-003 | Consent to sharing contact details is recorded with a timestamp for buyers and on each listing for farmers | Built |
| SEC-004 | Every marketplace endpoint except buyer sign-up requires a signed-in user | Built |
| SEC-005 | Passwords and USSD PINs are stored hashed | Built |
| SEC-006 | The USSD callback accepts requests only from Africa's Talking | Not built for the farmer menu; needed before launch |
| SEC-007 | Secrets are supplied through environment variables and never committed | Template provided |
| SEC-008 | Users can ask for their account and data to be deleted | Not built |

## 11. Integrations

| Integration | Used for | Status |
|---|---|---|
| Africa's Talking SMS | OTP, inquiry notifications, moderation notices | Built; account and credentials needed |
| Africa's Talking USSD | Farmer menu | Built; a USSD code must be registered |
| ZNFU market prices | Daily open-market prices | Built |
| Lipila | Mobile money | Built, unused |
| Firebase | Push notifications | Needs a new Firebase project for this app |
| ZIAMIS farmer registry | Optional lookup of a farmer by NRC | Built; access not arranged |

## 12. Success measures

The study sets no targets. Numbers need to be set once the size of the test group is known.

| Measure | What it shows |
|---|---|
| Farmers and buyers interviewed before and during the build | Whether the demand assumption has been tested |
| Farmers verified who post at least one listing | Farmer adoption |
| Share of listings posted through USSD | Whether the basic-phone channel matters |
| Listings that receive at least one inquiry | Whether buyers find what they need |
| Lots receiving at least two offers and pickups agreed before the ready date | Choice and planning |
| Sales confirmed by both parties and collections by the agreed date | Completion and reliability |
| Listings removed by moderators, as a share of all listings | Listing quality |
| Average rating, and share of completed deals that are rated | Trust |

## 13. Out of scope for the first version

- **In-app payment.** The code exists and is switched off in practice: nothing in the core flow takes money.
- **Operating a transport fleet.** Drivers and partners provide vehicles and confirm road access.
- **Revenue.** Commission on sales, a monthly fee for larger buyers, and partnerships with agricultural organisations are possibilities for later.
- **Government programme features.** FRA purchasing and FISP input subsidies were removed from the inherited code.
- **A separate public buyer website.** Buyers use the Android app.

## 14. Risks

| Risk | Likelihood | Impact | Response |
|---|---|---|---|
| Demand is unproven | Medium | High | Interviews before and during the build; review after user testing |
| Low farmer adoption | Medium | High | Start with a small group; work through cooperatives, extension officers and community groups |
| Too few local buyers or drivers | High | High | Recruit traders, cooperatives and transporters before the pilot |
| Poor internet in rural areas | High | Medium | USSD and SMS; keep the app light |
| Fake or unreliable listings | Medium | Medium | Verified farmers only; reports; moderator takedown; ratings |
| SMS and USSD costs exceed the budget | Medium | Medium | Get quotes; one SMS per inquiry, not per message |
| Inherited code is larger than a first version needs | Medium | Medium | Leave the supporting modules switched off until needed |
| Limited build experience | Medium | Medium | iHub mentorship on USSD, authentication and deployment |

## 15. Delivery roadmap

| Phase | Scope | Exit condition | State |
|---|---|---|---|
| **0. Research** | Speak to farmers and buyers in and around Lusaka | Demand assumption confirmed or revised | Not started |
| **1. Backend core** | Accounts, consent, farmer registry, listings, search, contact, moderation, USSD selling | A farmer can list and a buyer can contact them through the API | Done |
| **2. Farmer app screens** | Post, edit and close listings; see inquiries; confirm deals; rate | A farmer can do the whole flow in the app | Implemented, pending field validation |
| **3. Buyer client** | Sign-up, search, listing detail, contact, rate | A buyer can do the whole flow without the API tools | Implemented, pending field validation |
| **4. Launch readiness** | Africa's Talking account and USSD code, hosting, translations of new menus, own Firebase project and branding | The stack runs on a public server with real SMS | Not started |
| **5. User testing and review** | Test with a small group of farmers and buyers | Results reviewed and next steps decided | Not started |

## 16. Acceptance criteria

The first version is accepted when every MUST requirement can be demonstrated and these criteria hold.

| AC | Module | Criterion | Automated test |
|---|---|---|---|
| AC-01 | Accounts | A buyer cannot register until the phone number is verified by OTP, and cannot register without accepting the terms and consenting to share contact details | Yes |
| AC-02 | Registry | An unverified farmer who tries to post a listing is refused with a clear message, in the API and on USSD | Yes |
| AC-03 | Listings | A verified farmer posts a listing and it appears in search with the farmer's district, without their phone number | Yes |
| AC-04 | Listings | A buyer account cannot post a listing | Yes |
| AC-05 | Search | Searching by text, district and maximum price returns only matching open listings | Yes |
| AC-06 | Search | A sold, expired or removed listing does not appear in search | Yes |
| AC-07 | Contact | When a buyer contacts a farmer, the farmer's phone receives one SMS containing the buyer's number and the listing reference, and the buyer sees the farmer's number | Yes |
| AC-08 | Contact | If the SMS gateway fails, the inquiry is still saved | Yes |
| AC-09 | Trust | A rating is refused before the farmer confirms the deal, accepted once after, and refused a second time | Yes |
| AC-10 | Moderation | A buyer reports a listing; it appears in the moderator's queue; the moderator removes it with a reason; the farmer is sent the reason by SMS; buyers can no longer open it | Yes |
| AC-11 | Moderation | A buyer or farmer cannot remove a listing or read the report queue | Yes |
| AC-12 | USSD | A farmer signs in with a registered phone number and PIN, posts a listing in five steps, and receives the reference code on screen | Yes |
| AC-13 | USSD | A farmer marks a listing sold from the USSD menu | Yes |
| AC-14 | App | Farmer lists a crop and confirms a sale after receipt | Implemented, field test pending |
| AC-15 | Buyer | Buyer registers, searches and contacts a farmer | Implemented, field test pending |
| AC-16 | Launch | The USSD flow works on a real handset through a registered code | No |

## 17. Open questions

Questions from v0.1 that the design now answers:

- **What does basic verification mean?** An extension officer or moderator verifies the farmer, and only verified farmers can list (FRM-004, FRM-006).
- **How does a rating know a deal took place?** The farmer confirms the deal on the inquiry; only then can either side rate (TRU-002).
- **How is contact made?** By ordinary call or SMS, after an inquiry releases the numbers (CON-002, CON-003).

Still open:

1. **Demand.** Do farmers and buyers around Lusaka want this?
2. **Buyer client.** A buyer app, a web page, or USSD for buyers? This decides phase 3.
3. **Costs.** What are the actual hosting, SMS, USSD code and app store costs?
4. **Local language.** Bemba or Nyanja first for the new selling menus?
5. **Confirmation.** Can farmers and buyers complete the two confirmations unaided? Contact-only enquiries retain farmer confirmation.
6. **Data protection.** Which specific obligations apply, and is registration with the regulator needed?
7. **Supporting modules.** FarmerScore, CropGuard, payments, the ledger and the WhatsApp bot are kept. Which, if any, should farmers see in the first version?
8. **Produce prices.** Market prices include beans where observations exist. Is that useful to farmers selling vegetables?
