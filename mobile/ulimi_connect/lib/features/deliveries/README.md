# Delivery routes and location sharing

The mobile app uses two optional map pins. The request accepts typed stops, pins, or both. A route requires both pins. Saving a request does not wait for a route or a second delivery list request.

The Show road route action submits the two pins to the OSRM driving route service displayed in the app. Driver fixes and account details are excluded. The default is the [public demo service](https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server). Set `--dart-define=OSRM_URL=https://your-routing-host` to a compatible service before deploying at scale. Estimates do not account for traffic, load limits or truck-specific restrictions. Map tiles and routing data are based on [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

The debug build includes three example routes in `assets/sample_roads.json` retrieved from OSRM on 12 December 2026. The in-transit example advances along the geometry for demonstration. No sample creates an order or sends a location.

For a real trip, the assigned driver opens delivery details after collection and taps Share location. Sharing runs in the foreground, stops on leaving the details page or backgrounding the app, and requires location permission. The farmer opens the moving delivery and the app checks for a fix every 15 seconds. A fix within its reported accuracy and 25 metres of the selected route can be displayed on the road. Other fixes stay at their reported position.

The authenticated location endpoint under `/api/v1/deliveries/<id>/location/` keeps one fix in Django cache for up to 90 seconds. Use shared Redis across backend workers and HTTPS for deployed environments. The local in-memory cache is for single-process development. No background location service is required.
