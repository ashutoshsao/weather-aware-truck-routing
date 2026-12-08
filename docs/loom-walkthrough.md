# Loom walkthrough

Target **about seven minutes**. Use the hosted planner and rehearse the route shortly before recording. Browser, code, and test results should reflect the same revision.

| Time | On screen | Talking point |
|---|---|---|
| 0:00–0:45 | Hosted app and trip form | “This planner compares truck routes by the weather forecast at the time the driver would reach each part of the trip.” |
| 0:45–2:15 | Billings, MT to Spokane, WA, 45,000 lb, 10-mile spacing, departing 5:00 PM Mountain | Plan the trip and open the comparison. Route 3 has 40 Severe miles and ranks last; Route 1 beats Route 2 on average risk (0.22 vs 0.26). Explain that 35–44 mph wind becomes Severe above 40,000 lb of cargo. |
| 2:15–3:30 | Select Route 3 and the Severe checkpoint at mile 190, east of Great Falls, MT (ETA ≈ 8:24 PM Mountain, 41 mph wind) | Point out the ETA, weather values, and risk factor. Trace the highlighted road stretch leading into a higher-risk checkpoint. |
| 3:30–4:45 | Forecast timeline and the browser network panel | Scrub through several hours. Show that checkpoint ratings stay tied to their ETAs and that moving the slider does not fetch another forecast. |
| 4:45–6:15 | Risk logic and a boundary test | Open `backend/domain/risk.py` and `backend/tests/test_risk.py`. Explain one strict cargo boundary and how missing forecasts affect ranking. |
| 6:15–7:00 | Hosted result and README | Mention estimated driving time, changing forecast coverage, and fewer than three route alternatives. Point reviewers to the local setup and tests. |

If the forecast is calm, show the live result and then use a clearly labeled test fixture for a No Travel example. Keep account consoles and keys outside the recording window. Before sharing, play the video, confirm the 5–10-minute duration, and verify access in a signed-out window.
