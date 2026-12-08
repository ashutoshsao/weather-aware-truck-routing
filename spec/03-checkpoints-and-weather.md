# 03 · Checkpoints and arrival-time weather

**Status** — Approved. Checkpoint sampling, arrival-time weather, and the risk handoff are implemented. The API and UI specs cover serving and displaying the results.

Convert each truck route into checkpoints, estimate when the truck reaches them, and look up the forecast for those places and times. Pass the results to the risk engine from [Spec 01](01-risk-and-recommendation.md).

## Place the checkpoints and calculate arrival times

- Use the selected interval of 10, 25, or 50 miles. Default to 25. Include the origin, every interval strictly before the end, and the destination once. A 100-mile route at 25-mile spacing has checkpoints at 0, 25, 50, 75, and 100 miles. A 92-mile route ends with a 17-mile stretch. A route shorter than the interval still has its two endpoints.
- Use the cumulative road distances and driving times from [Spec 02](02-routing-and-geocoding.md). Convert miles to meters using 1 mile = 1,609.344 meters. For a target between two vertices, interpolate its coordinates along that polyline segment and its driving time by the same fraction of road distance. Use the provider's exact endpoint times. If several interior vertices share the target distance, use the first arrival at that distance.
- Convert departure to UTC before adding elapsed seconds. Keep ETA and elapsed driving time on each checkpoint. Show times in the origin's time zone with its label so trips across time zones or daylight-saving changes retain a consistent clock on the map.
- Use TomTom's estimated driving time for this assessment. Trip plans do not include driver breaks or waiting for a storm to pass. A new departure time produces new checkpoint ETAs and a new forecast-based comparison.

## Fetch and match the forecast

Request hourly `wind_speed_10m`, `wind_gusts_10m`, `rain`, `showers`, and `snowfall` from Open-Meteo `/v1/forecast`. Use `wind_speed_unit=mph`, `precipitation_unit=inch`, `timezone=GMT`, and `timeformat=unixtime`. Read `hourly_units` before scoring. Convert centimeters of snowfall depth to inches if needed. [Open-Meteo Forecast API](https://open-meteo.com/en/docs)

| Field | At an exact hour such as 14:00 UTC | Between hours, such as 13:20 UTC |
|---|---|---|
| Sustained wind | Read the 14:00 speed | Interpolate one third of the way from the 13:00 speed to the 14:00 speed |
| Liquid rain | Add `rain` and `showers` from the hour ending at 14:00 | Use the same hour ending at 14:00 |
| Snowfall | Use depth accumulated during the hour ending at 14:00 | Use the same hour ending at 14:00 |
| Gust, for display | Show the maximum for the hour ending at 14:00 | Use the same hour ending at 14:00 |

Wind is an instantaneous forecast. Rain and snowfall are preceding-hour totals used as one-hour rates. Gusts are preceding-hour maxima. Apply the same lookup to every route and use this lookup again for the heatmap's selected time in Spec 05. [Open-Meteo hourly variable definitions](https://open-meteo.com/en/docs#hourly=)

## Batching, cache, and missing data

- Compute the UTC hour or pair of hours needed per checkpoint. Fetch the required date slices in multi-location batches of up to 50 coordinate pairs, with up to four requests in flight. Use one request for each batch on a given UTC date. Deduplicate coordinates rounded to five decimal places for fetching and caching. Keep the full-precision coordinates for markers and distance calculations.
- Cache successful hourly series by rounded coordinate and UTC date for 15 minutes in the weather client. Keep that client alive across plan requests so the process can reuse the cache. Store the time the series was fetched upstream and preserve it on cache hits. If a route uses several fetches, report the oldest fetch time used so the displayed timestamp reflects the least recent contributing data. The heatmap may carry its own fetch time.
- Represent a missing required value as unknown. A missing wind bracket or a missing component of the rain total leaves that reading unknown. Gusts are optional. Preserve available readings, including valid zeroes. For an ETA beyond the provider horizon, a missing timestamp, or a failed batch, apply this rule only to affected checkpoints. Keep the route geometry and valid forecasts so Spec 01 can report coverage and rank eligible routes.
- The handoff includes route ID, checkpoint coordinate, cumulative miles, elapsed driving seconds, UTC ETA, available weather, and forecast fetch time. Pass cumulative miles and the three scoring values into the existing risk engine. Display checkpoint risk at ETA. The heatmap shows forecast conditions at the slider's selected time.

## Acceptance checks

- Verify interval choices, endpoints, exact multiples, short routes, a short final segment, and variable-speed ETA interpolation.
- Verify UTC arithmetic for an offset departure crossing midnight or a daylight-saving transition.
- At an exact hour and between hours, verify wind interpolation, the preceding-hour precipitation bucket, liquid-rain addition, snowfall units, and optional gusts.
- Exercise a midnight lookup that needs two UTC dates, duplicate locations, expired cache entries, mixed fetch timestamps, rate limits, and missing values. Verify that failed batches preserve the routes and forecasts obtained from other batches.
