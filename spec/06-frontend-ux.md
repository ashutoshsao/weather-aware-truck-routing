# 06 · Trip planner screen

**Status** — Approved and implemented in `frontend/`. The browser fixtures are in `frontend/tests/planner.browser.spec.ts`.

Build the React planner that connects the form, route API, checkpoint details, and forecast timeline. A driver or dispatcher should be able to enter a trip, see why a route ranked first, and inspect where forecast risk affects it.

## Layout and visual direction

- On desktop, place trip inputs and route comparison in a left rail with a wide map to the right. Anchor the forecast timeline along the map's lower edge and leave room for attribution. On narrow screens, use the order **trip form → route summary → map and timeline → checkpoint details**. Keep the timeline in the page flow on mobile so it does not cover the map or controls.
- Use a quiet map with a cool slate interface and high-contrast route lines. Use Barlow Condensed for compact route and time headings, Inter for controls and body text, and tabular numerals for distances and hours. Pair colors with visible risk labels and line treatments so the design remains readable without color.
- Use OpenFreeMap Positron as the base style and keep attribution visible. Use the existing MapLibre package directly with React, and reuse the forecast layer and timeline from Spec 05. Use Vite's development proxy for `/api`. [OpenFreeMap Quick Start](https://openfreemap.org/quick_start/)

## Enter a trip

- Provide **Origin**, **Destination**, **Departure**, **Cargo weight (lb)**, **Checkpoint spacing**, and **Plan trip**. Start with **Leave now** and 25-mile spacing. Let the user choose 10, 25, or 50 miles. Explain that weight is cargo and that routing uses the estimated empty vehicle weight documented in Spec 02.
- Start address suggestions after two characters, debounce requests, and cancel stale ones. The keyboard can navigate, select, or dismiss the suggestion list. Editing a selected place clears it. Give no matches and lookup failure distinct messages.
- For a scheduled departure, show the origin time zone beside the input. Use Temporal with a polyfill to resolve local time. Ask the user to choose which offset applies if an hour occurs twice, and ask for a different time if the hour is skipped. If lookup supplies no zone, request an explicit UTC offset for a scheduled departure. [Temporal time-zone documentation](https://tc39.es/proposal-temporal/docs/timezone.html)
- Map API validation errors to the corresponding fields and focus the first invalid field on submit. During a new request, keep the previous plan on screen with its departure and a planning indicator. Keep the last result visible if replanning fails and label it as the previous plan.

## Compare and inspect routes

- Show the recommendation, deciding reason, and route count notice above the cards. Use **Recommended based on forecast** when the API recommends a route. If the API withholds a recommendation, show its warning or explanation and keep all available routes selectable. Show the time each route's forecast was fetched and mark routes with incomplete coverage.
- Each card shows distance, estimated driving time, and a horizontal breakdown of risk miles including unknown miles. Show numeric miles and labels alongside the graphic. Default to the recommended route when present, otherwise the first ranked route, then the first available route. Keep the recommended badge independent of the selected route.
- Show all routes on the map. Draw the selected route in front, mark the recommendation, and provide compact distance and time labels where they fit. Selecting a route on the map or in its card updates the same selection. Fit all routes when a new plan arrives, using the short longitudinal span across the dateline where applicable.
- Color the selected route's road stretches with `segmentRiskLevels`, including a distinct dashed treatment for unknown forecasts. To preserve curves and disambiguate nearby or looping roads, add `geometryIndex` to each API checkpoint and insert checkpoint positions into the returned `LineString` where needed. Draw each stretch from the geometry slice between its two checkpoint indices. Keep the existing risk calculation and endpoint coordinates.
- Show checkpoints for the selected route. A checkpoint popup and keyboard-accessible checkpoint list expose its mile, ETA in the origin clock, wind, gust, rain, snow, risk label, and deciding factors. Missing values appear as unavailable. The checkpoint legend reads **Risk at arrival**. The separate heatmap legend reads **Forecast risk** and its time label changes with the slider.

## Errors and performance

- Give address lookup, route planning, map tiles, and the heatmap their own loading or error states. A heatmap or tile failure leaves the route cards and accessible checkpoint list usable. Use Spec 04's error codes and wording that tells the user how to recover.
- Keep one map instance and stable route sources while the forecast timeline changes. Mount the timeline after plan data is available. On a new plan, reset the timeline to departure, cancel the stale forecast load, and replace sources owned by the previous plan. Selecting a route should update the map and details without fetching new weather.
- Check a full 200-point overlay with desktop and mobile layouts. Verify smooth slider updates, pan and zoom, visible focus, and keyboard access to all controls. Respect reduced-motion settings for camera changes and keep playback user-initiated.

## Acceptance checks

- Complete the trip flow from typed city names to a route recommendation, then inspect a checkpoint and scrub the forecast timeline. Repeat in a narrow viewport and with the keyboard.
- Exercise one-route, partial-forecast, and no-recommendation responses. Confirm that a stretch leading into a No Travel checkpoint is highlighted before that checkpoint and follows the underlying road shape.
- Exercise invalid departures, a provider error, a stale autocomplete response, and a new plan submitted while the previous heatmap is loading. Confirm that each error leaves independent parts of the screen usable.
- Verify one heatmap request per plan, aside from explicit retries. Check that scrubbing leaves route selection, checkpoint risks, and the map source intact. Run the production build and type check.

## Local run

Run `uv run --locked --python 3.12 python manage.py runserver` with `TOMTOM_API_KEY` set in the backend environment. In a second terminal, install the frontend dependencies with `pnpm --dir frontend install --frozen-lockfile` and start Vite with `pnpm --dir frontend dev`. The frontend proxies API requests to Django on port 8000. Browser tests run with fixture responses using `pnpm --dir frontend test:browser` after Playwright Chromium is installed.
