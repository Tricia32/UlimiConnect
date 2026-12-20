# Ulimi Connect pilot walkthrough

Use test accounts and sample data in an isolated environment. Obtain participant consent before a field session. Keep real phone numbers and PINs off shared screens. For a local demo use the development SMS backend, a verified farmer, two separate buyer accounts and an available driver. See [Setup and sign-in](SETUP_AND_SIGN_IN.md) and [Operations](admin-web/README.md) for provisioning. Run `python manage.py migrate` from the backend before opening the app.

## Test the decision

1. In Django admin, enter a dated farm-gate or town-market observation under Market prices. Set the crop, district, province, market, season, source and unit. Use a meda for a five-litre volume. The app compares weights on a 50 kg basis. It keeps meda separate. Exchange prices are a separate reference.
2. As a farmer, open Market prices. Identify where the price was observed, its date and unit. Then open Sell produce and publish 10 meda of beans with a public landmark. Use today as the ready date to test the full sale. Use a future date for the separate harvest-planning exercise. Only pin a meeting point you want to share.
3. From Buyer, register a trader with a separate phone, verify the code and sign in. Search by district or listing reference. Offer K125 per meda with buyer collection. With the second buyer account offer K135 per meda, turn off **I will collect** and enter the delivery landmark.
4. As the driver, open **Find loads and quote**. Check access, vehicle capacity and availability. Quote K150 for the whole trip. An accepted quote commits the driver to the assignment.
5. Open **Buyer offers** as the farmer. Ask the participant to select an offer and explain the proceeds before revealing the calculation. Buyer collection yields K1,250. Delivery yields K1,350 less K150, or K1,200. Other production costs are excluded.
6. Pick the trader for the higher net return. For a second exercise use a fresh lot and accept a driver quote. Check that only the selected driver sees the assignment. Record collection, transit and delivery. In either exercise the buyer confirms receipt on or after the pickup date, then the farmer confirms the sale. Both can rate. No money moves in the app.
7. Test a missed collection. Release a buyer pickup before receipt, or have operations cancel a driver trip first. Check that the lot becomes available again after the farmer declines or buyer cancels the agreement. A separate USSD pickup must also be resolved before booking another trip for that lot.

## Test basic-phone access

Use the configured provider code in a test environment. The project does not provision a live short code. Sign in with a registered phone and PIN. Try the English and draft Bemba, Nyanja and Tonga menus separately.

| Menu | What to observe |
|---|---|
| 1 Sell produce | Enter produce, quantity, unit and price. Choose 3 at confirmation to enter a future harvest date as DDMMYYYY. |
| 2 My listings | Locate the reference and check buyer interest. |
| 3 Market prices | Identify the unit, market and date. Press 9 to see more. |
| 7 Offers | Compare net returns with 9. Press 1 only on the intended offer. Return after buyer receipt to confirm the sale. |
| 8 Pickup or call | Choose a listing and destination for a separate pickup, or request a callback from the registering extension officer if available. |

## Record outcomes

Include women, older farmers, basic-phone users, traders, cooperatives and drivers. Observe each task before giving help. Record an anonymous session identifier, language, device type, task, success without assistance, point of confusion, time taken and any timeout. Ask what the participant would do if the road became impassable or no driver quoted. Ask a fluent local speaker to verify the wording in each language. Repeat in the actual pilot district.

From the backend, run the following against the pilot database with the pilot start date and district.

```sh
python manage.py market_pilot --since 2026-12-20 --district Nchelenge
```

The report groups listings by creation date and district. It counts distinct bidders across offer history, including withdrawn bids. Compare pickup dates only for driver trips with recorded collection timestamps. Report missed pickups separately. Agreement before the listed ready date is a proxy for planning. Confirm actual harvest dates and proceeds with participants. Separate trial records from real sales.
