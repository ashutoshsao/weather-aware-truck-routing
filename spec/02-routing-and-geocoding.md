# 02 · Truck routing and address lookup

**Status** — Approved. The backend adapter and fixture checks are implemented in `backend/providers/tomtom.py` and `backend/tests/test_tomtom.py`. The API and UI specs cover connecting the adapter to the app.

Resolve an origin and destination to map coordinates. Ask TomTom for up to three distinct truck routes and return each route's road geometry, distance, and estimated driving time. The weather stage uses those results to place checkpoints and find their arrival times. Each request plans from the supplied origin and departure time.

## Address lookup

- The backend calls TomTom Fuzzy Search at `GET /search/2/search/{query}.json` with the escaped query, `typeahead=true`, `countrySet=US`, `limit=5`, and `timeZone=iana`. Return each suggestion's label, coordinates, and IANA time-zone ID when provided. Use `address.freeformAddress` for the label and include the business name for named places. Keep the API key server-side. [TomTom Fuzzy Search](https://docs.tomtom.com/search-api/documentation/search-service/fuzzy-search)
- The user selects a suggestion for each endpoint so cities or streets with the same name remain distinguishable. Editing the text clears that selection. An empty result is a normal response. The UI spec will cover debounce and stale responses while typing.
- Interpret the departure in the origin's time zone. If the lookup lacks a time zone, ask for an explicit time zone or UTC offset. The routing adapter takes an offset-aware timestamp. The API and UI specs will define how the form handles local times that occur twice or are skipped at a daylight-saving transition.

## Route requests

Use `GET /routing/1/calculateRoute/{originLat},{originLon}:{destinationLat},{destinationLon}/json`. Send `travelMode=truck`, `vehicleCommercial=true`, `traffic=true`, the offset-aware `departAt`, and the estimated gross weight in `vehicleWeight`. Send `routeRepresentation=polyline` and repeat `extendedRouteRepresentation` as two parameters, once for `distance` and once for `travelTime`. [TomTom Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route)

Use **cargo weight in pounds** for weather scoring and **estimated gross vehicle weight in whole kilograms** for routing. The gross estimate is `(cargo lb + 35,000 lb assumed empty vehicle) × 0.45359237`, rounded up to a whole kilogram. The form and README should identify the empty-weight assumption. Truck dimensions and axle details are outside the supplied vehicle inputs.

### Finding three choices

1. Request `routeType=fastest`, `maxAlternatives=2`, and `alternativeType=anyRoute`. TomTom may return fewer alternatives than requested. [TomTom Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route)
2. If a successful response yields fewer than three distinct candidates, try at most one `routeType=short` and one `routeType=eco` request, each with `maxAlternatives=0`. Keep the same endpoints, vehicle, departure, and traffic settings. Stop when there are three. Keep the original route and alternative order, then append any distinct fallback routes in request order.
3. Treat identical geometry as a duplicate. For slightly different point spacing, compare both polylines in both directions. A near-duplicate must have every vertex and every 50-meter along-line sample within 30 meters of the other polyline, and the route lengths must differ by at most 1%. These are tolerance defaults for map geometry. Preserve a route whose short detour falls outside the tolerance even when most of its length is shared.
4. If there are one or two distinct routes after the fallback, return those with a message such as “2 distinct truck routes found.” Keep fallback requests bounded to route profiles. If the main request finds no route, report that result. Keep any usable candidates when an optional fallback fails.

## Geometry and driving time handoff

- Return a route ID, ordered coordinates, summary length in meters, estimated driving time in seconds, and a cumulative distance and driving time for each vertex. Request routes between two endpoints, so each retained candidate is expected to have one leg. The sampler in Spec 03 converts meters to miles, places checkpoints, and adds elapsed time to the departure instant.
- Read `routes[].legs[].points` and the `progress` entries indexed by `pointIndex`. Keep the provider's first and last progress anchors. Fill each gap between anchors by interpolating distance and driving time in proportion to the cumulative straight-line length of the intervening polyline segments. Use Haversine distances for those proportions. Preserve nondecreasing distance and time and check that the final anchor agrees with the route summary. [TomTom progress fields](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route)
- Reject a candidate with unusable geometry, missing endpoint anchors, or inconsistent cumulative values. Retain other usable candidates and distinguish invalid provider data from a successful no-route result. Estimated driving time is the provider's output. Spec 03 will decide whether planned stops adjust checkpoint ETAs.

## Acceptance checks

- An address query with spaces, punctuation, or Unicode is escaped, and ambiguous suggestions include enough label detail to select the right place. An empty result shows no matches. The key is absent from browser payloads, client errors, and logs.
- Verify longitude and latitude order at the provider and map boundaries, the exact gross-weight conversion, the departure offset, and both repeated progress parameters on every route request.
- Cover three candidates on the first request, duplicate geometry with different point spacing, a meaningful short detour, a one-route response, and a fallback timeout that preserves existing routes.
- Cover sparse progress with unevenly spaced vertices, out-of-range indexes, inconsistent endpoints, invalid coordinates, and provider responses that indicate no route, a timeout, or rate limiting. Use fixture-based tests so the suite runs without a live API key.
