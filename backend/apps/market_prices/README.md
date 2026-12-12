# ZAMACE exchange prices

Run from `backend` with the Python environment activated.

```sh
python manage.py migrate market_prices
python manage.py sync_zamace
```

The importer reads the public [ZMW spot feed](https://api.zamace.co.zm/api/v1/website/markets/public_retrieve_zmw_spot_market_prices) and [ZMW history feed](https://api.zamace.co.zm/api/v1/website/markets/public_retrieve_zmw_historical_spot_market_prices). It uses the exchange UUID to update existing observations. The feeds contain a limited set of records. Each successful import archives observations that leave the spot feed. A failed or empty spot fetch retains the previous snapshot. A history-only outage logs a warning and allows the spot import to proceed.

Celery Beat schedules `market_prices.refresh_zamace` at 06:15, 12:15 and 18:15 Africa/Lusaka. Use the existing Beat and worker services with a shared broker. For local development with Django alone, rerun the command to refresh. Pulling down in the mobile app reloads the stored data.

Authenticated `GET /api/v1/farmers/me/market-prices/` includes `exchange_prices` alongside the existing local results. Each card represents the most recent spot observation for one commodity, location and grade. Same-day ties use UUID order because the feed gives dates without times. The 50 kg equivalent is the tonne quote divided by 20, rounded to the nearest ngwee. The price excludes any adjustments for transport or handling. A quote is marked stale after seven days. Archived records are retained in `ZamaceQuote` and excluded from local price alerts and open-market calculations.

Confirm redistribution terms and permitted refresh frequency with ZAMACE before public rollout.
