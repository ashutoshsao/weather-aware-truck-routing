# Weather-Aware Truck Routing — Master Plan

> Spotter AI · Full Stack Developer assessment. Budget: **≤16 work hours, ≤4 days**.
> Deliverables: GitHub repo · hosted app · 5–10 min Loom.
> Workflow: this plan → one spec per area in `spec/` → build spec by spec → review → next.

---

## 1. What is being graded (and where hours go)

| Weight | Area | What "great" looks like |
|---|---|---|
| 40% | Routes, weather, risk & recommendation logic | Correct thresholds incl. edge boundaries, ETA-aligned weather, explainable recommendation, unit-tested |
| 40% | UI, map & heatmap smoothness/performance | Map never janks; slider scrubs 0–48h at 60fps with **zero network calls**; routes appear fast |
| 15% | Code quality | Pure domain core, thin adapters, typed contract, tests |
| 5%  | Docs & walkthrough | README with decisions/assumptions, Loom |

"Prioritize correctness and clarity over extra features" → no auth, no DB-backed history, no extras until the core is airtight.

---

## 2. Key decisions (recommended)

| Concern | Choice | Why |
|---|---|---|
| Backend | Django 5 + DRF, Python 3.12 (uv), `httpx` | Required stack; httpx for concurrent upstream calls |
| Frontend | React + Vite + TypeScript, scoped CSS and typed fetch calls | Form, route comparison, and map share the API contract |
| Map | MapLibre GL JS and OpenFreeMap Positron | WebGL route and forecast layers use the same map instance |
| Routing | **TomTom Routing API** `travelMode=truck`, `vehicleWeight`, `departAt`, `maxAlternatives=2` | Truck-aware + weight-aware, traffic-aware ETAs at departure time, up to 3 routes in one call, free tier 2.5k req/day |
| Per-point ETA | TomTom `extendedRouteRepresentation=distance` and `extendedRouteRepresentation=travelTime` | Gives cumulative distance and time at points along the polyline for ETA interpolation |
| Geocoding | TomTom Search (autocomplete), proxied by Django | Same key, key never reaches browser |
| Weather | **Open-Meteo** `/v1/forecast` hourly, `wind_speed_unit=mph`, `precipitation_unit=inch`, multi-location batching | Free, no key, 16-day hourly, many coordinates per request |
| Forecast cache | Process-local hourly series keyed by rounded coordinates and UTC date, with 15-minute expiry | Reuse forecasts across plans while retaining their original fetch times |
| Hosting | Single Docker image: Django + WhiteNoise serving the built SPA, on Railway/Fly.io | One URL, no CORS, no cold-start surprises for reviewers |

If TomTom returns fewer than three distinct routes, try the `short` and `eco` profiles, filter duplicate geometry, and return the available choices. See [Spec 02](02-routing-and-geocoding.md) for the fallback and timing rules.

---

## 3. Architecture

```
React SPA ──► /api/geocode?q=          (TomTom Search proxy)
          ──► POST /api/plan            routes + checkpoints + risk + recommendation
          ──► GET  /api/heatmap/{plan}  corridor grid × 49 hourly risk values  (loaded after routes render)

Django
 ├─ domain/      PURE: risk rules, load rules, segment-mile aggregation, recommendation ranking
 ├─ services/    checkpoints (polyline sampling + ETA interpolation), corridor grid builder
 ├─ providers/   tomtom.py, openmeteo.py  (thin HTTP adapters, cached, mockable)
 └─ api/         DRF serializers + views (input validation, error mapping)
```

Domain has no I/O → exhaustively unit-tested with table-driven tests on every threshold boundary.

---

## 4. Core logic (summary — details go in spec 01 & 03)

**Inputs:** origin, destination, departure datetime (with timezone), load weight (lb), sampling interval ∈ {10, 25, 50} mi (user toggle, default 25).

**Checkpoints:** origin, every N miles along each route, destination. Estimate arrival using TomTom's cumulative driving time, interpolated between polyline points. See [Spec 03](03-checkpoints-and-weather.md) for the weather lookup and cache.

**Weather at ETA:**
- Wind (instantaneous): interpolate between the two surrounding hourly values.
- Rain / snowfall ("preceding-hour sum" in Open-Meteo = in/hr): use the bucket that *contains* the ETA (value stamped at `ceil(ETA)`).
- Missing arrival-time weather → checkpoint marked unknown. Its adjoining segments count as unknown miles, and the route summary shows forecast coverage.

**Classification** (levels 0 Low · 1 Moderate · 2 High · 3 Severe · 4 No Travel), boundaries made explicit:

| | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind mph | <25 | [25,35) | [35,45) | [45,55) | ≥55 |
| Rain in/hr | <0.10 | [0.10,0.25) | [0.25,0.50) | [0.50,1.00] | >1.00 |
| Snow in/hr | <0.5 | [0.5,1.0) | [1.0,2.0) | [2.0,3.0] | >3.0 |

Load overrides on wind: ≥55 → No Travel (any load); [45,55) and load >30,000 lb → No Travel; [35,45) and load >40,000 lb → Severe.
Checkpoint level = max(wind_after_load, rain, snow), with the *driving factor* recorded for the UI ("Severe — wind 41 mph × 42,000 lb load").

**Risk miles:** each stretch between consecutive checkpoints is assigned the *worse* of its two endpoints (conservative) and its actual along-route length.

**Recommendation** — lexicographic, exactly the brief's order, with No Travel ranked above Severe:
1. fewest No Travel miles → 2. fewest Severe → 3. fewest High → 4. lowest distance-weighted avg risk → 5. shortest travel time.
Output includes a human reason per route ("B rejected: +18 Severe miles vs A").
Compare full-precision values for routes with complete forecast coverage. Show partial route summaries with unknown miles. If the top-ranked route has No Travel miles, show the ranking and a prominent warning, and withhold the recommendation. See [Spec 01](01-risk-and-recommendation.md) for the complete rules.

---

## 5. Heatmap (the 40% UI score lives here)

- Corridor = 25-mile buffer around the displayed routes. Grid spacing starts at 15 miles and increases as needed to cap the grid at 200 points.
- The backend applies the same load-aware risk rules to 49 hourly frames per point. It returns `points[]` and `values[point][hour]`, with `null` for missing forecasts. The map blends nearby grid points. See [Spec 05](05-heatmap.md).
- Frontend builds **one** GeoJSON source once; each feature carries `h0..h48`. The slider only swaps the paint expression `heatmap-weight = ["get", "h{n}"]` → GPU re-render, no refetch, no data re-upload.
- Slider hour 0 = departure time (labeled with absolute local time). Bonus that costs little: a truck marker on each route at the slider time, so the driver sees "where I'll be when that storm hits."
- Routes render first; heatmap loads independently with its own skeleton.

---

## 6. UI sketch

```
┌──────────────── Sidebar ────────────────┬──────────────── Map ─────────────────┐
│ Origin [autocomplete]  Dest [autocomp.] │  3 route lines (recommended = bold)  │
│ Depart [datetime]  Load [lb]            │  checkpoint dots colored by risk     │
│ Interval (10|25|50 mi)   [Plan route]   │  popup: ETA, wind/gust, rain, snow,  │
│─────────────────────────────────────────│         level + driving factor       │
│ ★ Recommended: Route A — why            │  heatmap layer (toggle)              │
│ Route cards: time · miles · risk-mile   │                                      │
│   stacked bar · avg risk · hover=focus  │ ─── 0h ●━━━━━━━━━━━━━━━━━━ 48h ───   │
│ Checkpoint table for selected route     │     Tue 14:00 local   ▶ play         │
└─────────────────────────────────────────┴──────────────────────────────────────┘
```
Mobile: form and route cards, then the map and timeline, then checkpoint details. See [Spec 06](06-frontend-ux.md).

---

## 7. Quality bar

- Backend: pytest; table tests for every threshold boundary + load rule; recorded fixtures for TomTom/Open-Meteo (no network in tests); ruff.
- Frontend: TS strict, eslint; a couple of component tests for risk formatting only if time allows.
- Errors: geocode miss, no route, upstream timeout/rate limit → clear UI messages, never a blank map.
- README: setup, env vars, architecture, every interpretation/assumption listed above, known limits.

---

## 8. Spec breakdown (written one at a time, approved before building)

| # | Spec | Covers |
|---|---|---|
| 01 | `01-risk-and-recommendation.md` | Thresholds, load rules, risk-mile aggregation, ranking + reasons, test table |
| 02 | `02-routing-and-geocoding.md` | TomTom calls, up to three distinct routes, polyline + cumulative time, address lookup |
| 03 | `03-checkpoints-and-weather.md` | Sampling at 10/25/50 mi, ETA interpolation, Open-Meteo batching, time alignment, caching |
| 04 | `04-api-contract.md` | Request/response schemas, errors, TS types |
| 05 | `05-heatmap.md` | Corridor grid, hourly risk score, payload format, GPU slider technique |
| 06 | `06-frontend-ux.md` | Layout, components, states, map interactions, performance rules |
| 07 | `07-deploy-and-docs.md` | Docker, hosting, env, README, Loom script |

---

## 9. Time budget (16h)

| Block | Hours |
|---|---|
| Specs (this + 01–07) | 1.5 |
| Backend: domain + tests | 2 |
| Backend: providers, checkpoints, API | 3 |
| Frontend: form, map, routes, cards | 4 |
| Heatmap + slider | 2 |
| Deploy | 1.5 |
| README + Loom | 1 |
| Buffer | 1 |

---

## 10. Open questions (need your call)

1. **Routing provider:** TomTom (recommended, truck + weight aware) vs HERE (also truck-aware) vs OSRM/ORS (free, but car-only or 100 km limit on alternatives).
2. **Slider origin:** hour 0 = departure time (recommended) or = now?
3. **Hosting:** single container on Railway/Fly (recommended) vs Vercel (FE) + Render (BE).
4. **Wind metric:** sustained 10 m wind for classification, gusts shown as info (recommended) vs gusts drive the level.
