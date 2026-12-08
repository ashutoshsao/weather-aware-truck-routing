# 05 · Forecast heatmap and 48-hour slider

**Status** — Approved. The heatmap endpoint, map overlay, and reusable timeline are implemented. Spec 06 mounts the timeline in the route planner and covers browser verification with the complete map.

Show how forecast risk moves across the trip corridor during the 48 hours after departure. Load this layer separately so the user can read and compare routes while the heatmap fetches. Checkpoint dots keep showing risk at each checkpoint's own ETA as defined in [Spec 03](03-checkpoints-and-weather.md).

## Where and when to sample

- Sample a corridor 25 miles on either side of the union of the displayed routes. Use a regular grid with a target spacing of 15 miles, increasing spacing for long trips to stay at or below 200 points. Generate candidates around route segments, keep centers within the corridor, and deduplicate cells shared by several routes. Include a representative point on the route if a very short trip would otherwise have an empty grid. Use geographic distances when filtering, including routes that cross the 180° meridian.
- Use 49 snapshots from departure through departure plus 48 elapsed hours. A 6:30 AM departure yields 6:30 AM, 7:30 AM, and so on. Perform time arithmetic in UTC and display the selected time in the plan's origin time zone or supplied offset.
- Fetch weather with the existing batching and cache from Spec 03. Evaluate the same wind, rain, snow, and cargo-weight rules used for checkpoint risk at every grid point and snapshot. Encode scores from 0 (Low) through 4 (No Travel). Use `null` when required weather is missing. The grid shows the surrounding forecast. It does not change the miles or ranking calculated from route checkpoints.

## API and caching

`GET /api/heatmap/{planId}` reads the saved inputs from [Spec 04](04-api-contract.md). Return `404 plan_not_found` for unavailable plans. Reuse a complete heatmap while its oldest contributing forecast is less than 15 minutes old and the plan ID still resolves. A partial response still returns `200` and can be retried to look for missing forecasts. Reuse successful weather slices on retry. If no cells have usable weather, return the same response shape with nulls so the frontend can show an unavailable state.

```ts
type HeatmapResponse = {
  planId: string;
  startsAt: string; // UTC instant for frame 0
  stepSeconds: 3600;
  frameCount: 49;
  gridSpacingMiles: number;
  points: Position[]; // Existing API type, [longitude, latitude]
  values: (0 | 1 | 2 | 3 | 4 | null)[][]; // values[pointIndex][hour]
  forecastFetchedAt: string | null; // Oldest upstream fetch contributing a usable score
};
```

## Map and slider behavior

- Build one GeoJSON point source per heatmap response. Give each feature its 49 preloaded values. Place the forecast heatmap below route and checkpoint layers so the selected route stays readable. Use MapLibre's heatmap layer and update its weight expression for the selected frame. Coalesce rapid slider events to one map update per animation frame. Slider input does not fetch data or rebuild the GeoJSON source. [MapLibre heatmap styling](https://maplibre.org/maplibre-style-spec/layers/#heatmap)
- Label the overlay **Forecast risk** and use a relative intensity legend. MapLibre blends contributions from nearby points, so the color indicates where higher forecast risk is concentrated. The checkpoint details provide the exact category and weather values for a checkpoint. [MapLibre heatmap color and weights](https://maplibre.org/maplibre-style-spec/layers/#heatmap-weight)
- Omit missing points from the risk blend and mark them in a subdued coverage layer. Distinguish an all-Low frame from a frame with no weather. Give the heatmap its own loading, retry, and off states while the routes remain visible.
- Support keyboard scrubbing from hour 0 to 48 and an optional play/pause control that steps through available frames. Show the actual forecast time next to the slider. Pause playback when the overlay is hidden or a new trip is submitted. Ignore responses from older plan IDs after a new route result appears.

## Acceptance checks

- Verify that overlapping routes share grid points, long routes stay within the point cap, and short routes produce a nonempty grid.
- Verify frame alignment for a half-hour departure and a daylight-saving transition, score agreement with the checkpoint rules, stable point order, and null values for missing data.
- Verify plan expiry, partial and empty forecast coverage, and cached repeat requests. Check that the heatmap updates independently of route rendering.
- Scrub and play through hours 0–48 on a full grid. Verify zero weather requests and no source replacement while adjusting the slider, and check that route interactions remain responsive.
