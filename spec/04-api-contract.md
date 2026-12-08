# 04 · Planner API contract

**Status** — Approved. Address lookup and planning are implemented in `backend/api/`. The matching frontend types are in `frontend/src/api/types.ts`. Spec 05 covers the heatmap endpoint.

Expose address suggestions and route planning through same-origin JSON endpoints. Django validates the form and calls the routing, checkpoint, weather, and scoring code from Specs 01–03. The frontend renders the returned scores and recommendation.

## Endpoints

| Method and path | Result |
|---|---|
| `GET /api/geocode?q=Denver` | `200` with up to five U.S. matches. A search with no matches returns `{"suggestions":[]}`. |
| `POST /api/plan` | `201` with the available routes, checkpoint weather, risk summaries, recommendation, and a plan ID. |
| `GET /api/heatmap/{planId}` | Separate request after the routes render. Spec 05 defines and implements the heatmap response. |

Use the paths as shown, without trailing slashes. Trim the search query and require 2–120 characters. The form submits the two selected search results. Validate label length (1–250 characters), finite coordinates in range, and any supplied time-zone ID. Require distinct endpoint coordinates. Pass the coordinates directly to the routing adapter.

## Plan input

The public JSON uses camel case. Coordinates are `[longitude, latitude]`. Time and distance fields carry units in their names. Responses use UTC ISO 8601 instants with a `Z` suffix. Unknown readings use JSON `null`.

```ts
type Position = [longitude: number, latitude: number];
type IntervalMiles = 10 | 25 | 50;

type Place = {
  label: string;
  position: Position;
  timeZone: string | null;
};

type GeocodeResponse = { suggestions: Place[] };

type PlanRequest = {
  origin: Place;
  destination: Place;
  departureAt: string; // ISO 8601 with offset, or "now"
  cargoLbs: number;
  intervalMiles?: IntervalMiles;
};
```

- Accept cargo from 0 to 50,000 lb, inclusive. Require a finite numeric value. Default the interval to 25 miles.
- Accept a scheduled departure from server time through seven days ahead. The `"now"` option resolves once on the server and uses the same resolved instant for routing, checkpoints, and the heatmap. Keep the scheduled offset when calling TomTom.
- The form interprets scheduled wall time in the origin's time zone. When an ambiguous clock time occurs twice, ask the user to choose the offset. If it never occurs, ask for another time. Validate a scheduled timestamp against the origin zone when present. When lookup returns no zone, use the explicit offset from the scheduled timestamp. For `"now"` without an origin zone, show UTC.

## Plan output

```ts
type RiskLevel = "low" | "moderate" | "high" | "severe" | "no_travel";
type RiskFactor = "wind" | "rain" | "snow";

type Checkpoint = {
  position: Position;
  geometryIndex: number; // Index of this checkpoint in the route's LineString
  distanceMiles: number;
  elapsedDrivingSeconds: number;
  eta: string;
  weather: {
    windMph: number | null;
    gustMph: number | null;
    rainInPerHour: number | null;
    snowInPerHour: number | null;
    fetchedAt: string | null;
  };
  riskLevel: RiskLevel | null;
  riskFactors: RiskFactor[];
};

type PlannedRoute = {
  id: string;
  geometry: { type: "LineString"; coordinates: Position[] };
  distanceMiles: number;
  durationSeconds: number;
  checkpoints: Checkpoint[];
  segmentRiskLevels: (RiskLevel | null)[];
  riskMiles: Record<RiskLevel | "unknown", number>;
  forecastCoverage: number; // 0 through 1
  forecastFetchedAt: string | null;
  averageRisk: number | null;
};

type PlanResponse = {
  planId: string;
  departureAt: string;
  departureUtcOffsetMinutes: number;
  origin: Place;
  destination: Place;
  cargoLbs: number;
  intervalMiles: IntervalMiles;
  routes: PlannedRoute[];
  routeNotice: string | null;
  recommendation: {
    routeId: string | null;
    rankedRouteIds: string[];
    partialRouteIds: string[];
    explanation: string;
    warning: string | null;
  };
};
```

- Preserve the order of the routing provider's distinct candidates in `routes`. Use IDs within that plan to join the map, route cards, and recommendation. Keep ranking in `rankedRouteIds` and render the explanation from the risk engine. Preserve available values and zeroes, with all six mileage buckets present. Round only for display.
- `segmentRiskLevels[i]` describes the stretch from checkpoint `i` to checkpoint `i + 1`, based on the same rule used for risk miles. The checkpoints' `geometryIndex` values delimit that stretch in the returned line. The line includes inserted checkpoint positions, so a risk stretch follows the road's turns. A `null` route ID with a warning or an incomplete forecast is a valid plan response.
- Save an opaque plan ID with the departure instant, cargo weight, and route geometry so the heatmap can load separately without resending the route. Use a 60-minute cache lifetime. The local backend uses Django's process-local cache. Deployment with multiple workers needs a shared plan cache. Return `404 plan_not_found` when a plan ID is unavailable and keep already displayed routes usable. The heatmap starts at the resolved departure instant and contains 49 frames, one per elapsed hour through hour 48. Missing cells remain unknown. Spec 05 defines the grid, values, and caching of those frames.

## Error responses

Use `{"error":{"code":"invalid_input","message":"Check the highlighted fields.","fields":{"cargoLbs":["Enter a value from 0 to 50,000."]}}}`. Include `fields` for validation errors and use dotted names for nested fields. Messages are safe to show in the app. Keep upstream credentials and raw upstream bodies out of the response.

| HTTP | Code | When |
|---:|---|---|
| 400 | `invalid_input` | Invalid JSON or field values |
| 404 | `plan_not_found` | Unknown or expired heatmap plan ID |
| 422 | `no_route`, `unmatched_location` | TomTom reports no truck route or cannot match an endpoint to a road |
| 502 | `routing_failed` | Invalid or failed upstream routing or search response |
| 503 | `provider_rate_limited` | Search or the primary route request was rate limited |
| 504 | `provider_timeout` | Search or the primary route request timed out |

An optional routing fallback failure may still yield a plan with fewer routes. Weather gaps, including a failed weather batch, appear in the successful plan as unknown risk and reduced forecast coverage.

## Acceptance checks

- Exercise the two active endpoints with fixture providers. Check that invalid fields produce a `400` before a provider call and that search with no results returns `200`.
- Verify selected endpoint coordinates, departure offsets and clock changes, cargo bounds, and the default interval. Check that `"now"` yields one consistent instant.
- Verify the response schema with ranked, partial, and no-recommendation results, including an unknown stretch next to an unknown checkpoint. Confirm map coordinate order and forecast timestamps.
- Verify provider error mapping and that the plan ID resolves to the saved heatmap inputs until it expires. Spec 05 covers the heatmap endpoint's response to an expired ID. Frontend contract types mirror these schemas when the API is implemented.
