# Weather Route Planner

A U.S. truck trip planner that compares candidate routes using the weather forecast at each checkpoint's estimated arrival. It shows the reason for the recommendation and a separate 48-hour forecast overlay for the trip corridor.

[Hosted planner](https://spotter-weather-planner-production.up.railway.app)

## Run locally

You need Python 3.12, uv, Node 24, pnpm, and a TomTom key with access to Search and Routing. Copy `.env.example` to `.env`, then set `TOMTOM_API_KEY` in that local file. Open-Meteo powers forecast lookups.

```sh
uv run --locked --python 3.12 --env-file .env python manage.py runserver
```

In another terminal, start the Vite app and open the URL it prints. Vite proxies `/api` to Django on port 8000.

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend dev
```

### Docker

```sh
docker build -t spotter-weather-planner .
docker run --rm --env-file .env -p 8000:8000 spotter-weather-planner
```

The container serves the built UI and API at the same address. For a hosted deployment, set `PORT` if the platform does not provide it, use `DJANGO_DEBUG=0`, set a unique `DJANGO_SECRET_KEY`, and put the deployed hostname in `DJANGO_ALLOWED_HOSTS`. Configure the platform's health check to use `/health`. Run one Gunicorn worker and one replica because route plans and forecasts are cached in process memory. Restarting the service clears these caches.

## Try a trip

Select **Denver, CO** as the origin and **Salt Lake City, UT** as the destination. Try **42,000 lb** of cargo, **Leave now**, and **25 mi** checkpoint spacing. Inspect the ranked routes, select a checkpoint, and move the forecast slider. The displayed alternatives and forecast depend on when you plan the trip.

## How the planner works

- **Routes and ETAs.** TomTom returns up to three distinct truck routes. Routing uses the cargo weight plus a 35,000 lb empty vehicle estimate. We place checkpoints along the road geometry and interpolate driving time between provider vertices. The ETA model accounts for estimated driving time and does not schedule breaks or stops.
- **Forecast risk.** The app uses sustained wind, liquid rain, and snowfall depth at each checkpoint's ETA. Cargo weight affects the wind rules. Each road stretch takes the higher severity of its endpoints. A missing endpoint forecast makes that stretch unknown.
- **Recommendation.** Among fully assessed routes, compare No Travel miles, Severe miles, High miles, average risk weighted by distance, and driving time, in that order. If no fully assessed route has zero No Travel miles, the app withholds a recommendation. Routes with unknown miles remain visible with their forecast coverage.
- **Heatmap.** The heatmap samples up to 200 points around the routes at 49 hourly times from departure to hour 48. The browser loads those frames once per plan and scrubs them locally. Map colors show relative concentration of forecast risk. Checkpoint values always use the truck's estimated arrival.

The backend separates provider adapters, checkpoint and heatmap services, pure scoring rules, and Django API views. The React frontend renders the same route and forecast model on the map and in keyboard-accessible details.

## Verify changes

```sh
uv run --locked --python 3.12 python manage.py test backend/tests
pnpm --dir frontend test
pnpm --dir frontend typecheck
pnpm --dir frontend build
pnpm --dir frontend exec playwright install chromium --only-shell
pnpm --dir frontend test:browser
```

Automated API and browser tests use fixtures so they run without provider keys. Use a live trip to check provider availability separately. See the numbered specs in `spec/` for the detailed contracts.

Map tiles and map data are attributed on the map. Forecasts come from [Open-Meteo](https://open-meteo.com/). Address lookup and road routes come from TomTom.
