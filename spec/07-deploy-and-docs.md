# 07 · Deployment and submission

**Status** — Production image and README complete. The Railway deployment serves the planner over HTTPS. Live route verification, the repository submission link, and Loom are pending.

Package the planner for a reviewer to open at one HTTPS URL. Prepare the GitHub repository, README, and 5–10-minute Loom walkthrough. The final submission uses the three links requested in the assessment email.

## Production build

- Build one multi-stage Docker image. Build the Vite bundle with Node 24 and the checked-in pnpm lockfile. Install the Django runtime with Python 3.12 and the locked `uv` dependencies. Run the final image as a non-root user.
- Serve `/` and `/api/*` from Django on the same origin. Use WhiteNoise to compress and serve Vite's `/assets/*` files by their existing hashed names. Give hashed assets long-lived cache headers and let the browser revalidate the HTML entry point. Missing assets and API URLs should produce their own error responses. [WhiteNoise Django guide](https://whitenoise.readthedocs.io/en/stable/django.html)
- Run one threaded Gunicorn worker and one replica so route planning and the later heatmap request share the process-local cache. Bind to `0.0.0.0:$PORT`. Add `/health` to check that the service can serve the built app without calling map or weather providers. Restarting the service clears cached plans and forecasts. Multiple workers would require shared plan storage. [Railway health checks](https://docs.railway.com/deployments/healthchecks)
- Set `DJANGO_DEBUG=0`, a runtime `DJANGO_SECRET_KEY`, the deployed hostname in `DJANGO_ALLOWED_HOSTS`, and the server-side `TOMTOM_API_KEY`. Document the variables in `.env.example` with placeholders. Exclude secrets, local environments, caches, and test reports from the repo and image build context.

## Hosting and live verification

- Use one Railway service with the root `Dockerfile`, `/health` as its health check, and a Railway-generated HTTPS domain. Use an available account tier within the approved budget. Check the first load after inactivity before submitting. [Railway Docker builds](https://docs.railway.com/builds/dockerfiles) · [Public networking](https://docs.railway.com/networking/public-networking) · [Plans and pricing](https://docs.railway.com/pricing/plans)
- Keep Open-Meteo attribution visible and use the open endpoint for the evaluation prototype within the applicable terms and usage limits. Keep the heatmap cap, caching, and partial-forecast behavior. During the live check, confirm that the chosen demo trip returns enough weather to demonstrate route comparison. [Open-Meteo API plans and attribution](https://open-meteo.com/en/pricing)
- Build and smoke-test the image locally. Check `/health`, the root page, a production JS asset, and an API error response. On the hosted URL, use a fresh session to look up two cities, plan a truck trip, inspect a checkpoint, scrub the heatmap, and verify the browser sends no additional forecast requests while scrubbing. Verify the keyboard and narrow-screen layout. Use the same source revision for the published repo and hosted build.

## README and GitHub

- Put the hosted URL and Loom link near the top of the README once available. Include prerequisites, local and Docker run commands, backend and frontend test commands, environment variables, and a suggested trip such as Denver → Salt Lake City at 25-mile spacing.
- Explain the choices that affect results. Cover checkpoint ETAs, forecast alignment, distance-weighted risk, ranking order, when the app withholds a recommendation, the separate heatmap timeline, provider assumptions, and attribution. Document that live forecast conditions, distinct route availability, and forecast coverage vary. Use the existing specs for full detail.
- Verify that the GitHub repository is accessible to the assessment reviewer and contains the source, lockfiles, and README. Run the backend suite, frontend tests, Chromium scenarios, strict TypeScript check, and production build on the revision being shared.

## Loom walkthrough

Aim for about 7 minutes and use the actual hosted planner. Rehearse the route on the day of recording so changing weather does not surprise the walkthrough.

| Time | Show |
|---|---|
| 0:00–0:45 | The trip-planning problem and form inputs |
| 0:45–2:30 | Plan a trip, compare route options, and explain the factor that decided the recommendation |
| 2:30–3:45 | Inspect a checkpoint and show how the API's road geometry identifies the stretch before it |
| 3:45–5:00 | Scrub the 48-hour heatmap and contrast its selected forecast hour with each checkpoint's ETA |
| 5:00–6:30 | Walk through provider adapters, risk rules, and one test for a boundary or missing forecast |
| 6:30–7:00 | State assumptions and point to the setup instructions |

If live conditions are calm, show the live trip as it is and use a clearly identified test fixture to demonstrate a No Travel or missing-forecast case. Verify the recording is 5–10 minutes and that the reviewer can open it without signing in.

## Submission checklist

- GitHub code link opens with the intended reviewer permissions.
- Hosted link opens over HTTPS and completes the live trip and heatmap flow.
- Loom link opens, plays, and matches the hosted revision.
- Prepare the three links for the assessment question from Ena's email. Confirm access before submitting the form.
