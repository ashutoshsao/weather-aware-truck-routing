# Ambiguities in the Brief

Each item: **what's unclear → options → proposed resolution**. Tag: 🔴 needs your call · 🟡 proposed default, override if you disagree · 🟢 settled by careful reading.
Every resolution ends up in the README "Assumptions" section.

---

## A. Inputs

**A1 🔴 Load weight = cargo or gross vehicle weight?**
Rules say ">30,000 lb" / ">40,000 lb". An empty tractor-trailer is ~35,000 lb, so if this meant *gross* weight, every loaded truck would always trip both rules — the rules only make sense as **cargo** weight. But TomTom's `vehicleWeight` wants **gross** (kg).
→ Proposed: the input is cargo weight (used directly for the risk rules); routing gets `gross = cargo + 35,000 lb tare`, converted to kg. Validate cargo 0–50,000 lb.

**A2 🟡 Departure time zone.**
Browser timezone, origin timezone, or UTC?
→ Proposed: interpret in the **origin's local time zone** (that's how dispatch thinks), store UTC internally, show each ETA as origin-local with the tz label (also show checkpoint-local in the popup).

**A3 🟡 Valid departure window.**
Past dates? 10 days out? Forecasts reach 16 days; the heatmap reaches 48 h.
→ Proposed: allow now−1h … now+7 days. Checkpoints whose ETA is past the forecast horizon are flagged "no forecast" and left out of the risk math; the UI warns.

**A4 🟢 Region and units.** Miles, lb, in/hr → US/North America, imperial throughout.

**A5 🔴 "Every 10 / 25 / 50 miles": what does that mean?**
- (a) user picks one interval (toggle)
- (b) auto by trip length (e.g. <150 mi → 10, <600 → 25, else 50)
- (c) all three computed and shown side by side
→ Proposed: **(a) user toggle, default 25** (it explains itself and shows the risk-mile math reacting). (b) is defensible too: dense sampling on short trips, fewer API calls on long ones.

---

## B. Routes & travel time

**B1 🔴 Hours-of-Service (HOS) breaks.** *Biggest hidden ambiguity.*
US truckers legally drive ≤11 h, need a 30-min break after 8 h of driving, then 10 h off. A 1,500-mile trip is ~2.5 days in reality, not 22 h. Weather at a checkpoint depends completely on *when* the truck gets there, so ignoring HOS makes every ETA after hour 8 wrong. Spotter is a trucking company, so the graders know this.
- (a) pure driving time (simplest, literal reading)
- (b) simple HOS model: insert a 30-min break at 8 h and 10 h rest at 11 h; ETAs shift; stops shown on the map
→ Proposed: **(b)**. About 1 h of work, big credibility gain, and it fits "correctness". Can be a toggle (default on).

**B2 🟡 Exactly 3 routes, always?** Routing APIs often return 1–2 for short or remote trips.
→ Proposed: guarantee 3 (alternatives → re-request with other route types → a via-point detour), drop near-duplicates (>90% overlap). If fewer than 3 genuinely different routes exist, show what we have plus a note. Never show fake duplicates.

**B3 🟡 Travel time with or without traffic?**
→ Proposed: traffic-aware at the departure time (TomTom `departAt`), which makes the time trade-off real.

---

## C. Weather & risk classification

**C1 🟢 Overlapping boundaries.** 0.25, 0.50 and 1.00 (rain) and 1.0, 2.0 and 3.0 (snow) each appear in two columns. Wind "25–34 / 35–44" leaves gaps for decimals (34.6 mph?).
→ Each range includes its lower value and excludes its upper one: wind [25,35), rain [0.10,0.25), snow [0.5,1.0). The brief's top rows decide the top: rain Severe includes 1.00, No Travel >1.00; same for snow at 3.0. Wind No Travel ≥55. Every edge value gets a test.

**C2 🟡 "Rain": which variable?** Open-Meteo splits liquid rain into `rain` (large-scale) and `showers` (convective, i.e. thunderstorms). Using only `rain` misses thunderstorms, the most dangerous rain.
→ Proposed: rain rate = `rain + showers`.

**C3 🟢 Snow: depth or water equivalent?** Thresholds of 0.5–3 in/hr only make sense as **snow depth** (water equivalent is ~10× smaller). Open-Meteo `snowfall` is depth. Its unit still needs checking (spec 03).

**C4 🔴 Wind: sustained or gusts?**
→ Proposed: sustained 10 m wind drives the level; gusts are shown. Alternative: use gusts, which is more conservative but marks lots of moderate days as Severe.

**C5 🟡 Combining conditions.** Brief doesn't say. Take the worst of the three, or let them add up (moderate wind + moderate rain → High)?
→ Proposed: **take the worst** (it's literally what the table says); name the deciding factor. Compounding would be invented rules.

**C6 🟢 Load rules touch only wind.** 45–54 mph & ≤30,000 lb stays Severe; 35–44 & 30,001–40,000 stays High; exactly 30,000 / 40,000 does *not* trigger (">" is strict).

**C7 🟢 Ice / freezing rain / visibility / temperature.** Not in the rules → not scored. Possibly shown as info only (not planned).

**C8 🟡 Matching the forecast hour to the ETA.** Wind is an instant value; rain/snow are totals over the preceding hour.
→ Wind: blend the two neighbouring hours. Rain/snow: take the hour bucket that contains the ETA.

---

## D. Recommendation

**D1 🟢 Turning checkpoints into "miles".** The brief counts miles, but we measure points.
→ Each stretch between two consecutive checkpoints gets the worse level of its two ends, counted over its real road length.

**D2 🟢 "No Travel" missing from the ranking list.** Ranked worst: fewest No-Travel miles comes *before* fewest Severe miles. Otherwise a route through a No-Travel zone could "win".

**D3 🔴 Strict order vs "balancing".** Brief says "balancing risk and time" but then gives a strict order. Taken strictly, 0.3 fewer Severe miles beats a route 6 h faster.
- (a) strict order (literal)
- (b) strict order but miles compared after rounding / within a tolerance (e.g. differences < 1 mile count as equal)
→ Proposed: **(b) round miles to whole miles and average risk to 0.05**, then strict. Keeps the brief's order and avoids absurd near-ties. Documented with an example.

**D4 🟡 "Average risk" of what?** Per checkpoint or per mile; what number scale?
→ Proposed: score per level Low 0, Moderate 1, High 2, Severe 3, No Travel 4; average weighted by miles.

**D5 🟡 What if every route has No-Travel miles?**
→ Still rank them, but show a blocking banner: "No safe route at this departure time". (Stretch: suggest the next departure hour with zero No-Travel miles. Not planned unless time permits.)

---

## E. Map & heatmap

**E1 🔴 Heatmap of what?** "Weather heatmap": raw weather (precipitation, wind) or *risk*?
→ Proposed: default layer = **load-aware risk score** (ties to the app's purpose), with a toggle to switch to wind and precipitation. Cost is small: same data, just a different value per point.

**E2 🔴 Slider hour 0 = now or departure?**
→ Proposed: departure, labeled with real clock time, plus a truck marker on each route at that hour.

**E3 🟡 How wide is the "trip corridor"?**
→ Proposed: ~25 mi buffer around the union of all 3 routes; grid of ~0.3° spacing, capped at ~500 points.

**E4 🟡 Checkpoint colors vs slider: two different "times".** Checkpoints show risk *at the truck's ETA* (fixed); the heatmap shows weather *at the slider hour* (moves). Easy to confuse.
→ Proposed: checkpoint colors stay fixed and are labeled "at ETA"; the truck markers move with the slider. When the slider reaches a checkpoint's ETA, the two agree.

**E5 🟡 "Route summaries on the map".** On the map itself or in a sidebar?
→ Both: a small label on each route line (time · miles · risk badge) plus full cards in the sidebar.

---

## F. Deliverables & process

**F1 🔴 Deadline.** "≤4 days": counted from the email (Dec 4 → due Dec 8) or from when you start? Confirm with the recruiter if unsure; it decides how much of B1/E1/D5 we take on.

**F2 🟡 Reviewer load on the hosted app.** Free API quotas could run out during review.
→ Cache responses server-side; preload a demo route (e.g. Denver → Salt Lake City, a known weather corridor) whose results are already cached.

---

## Needs your call (summary)

| # | Question | Proposed |
|---|---|---|
| A1 | Load = cargo or gross? | Cargo; add 35k tare for routing |
| A5 | 10/25/50 meaning | User toggle, default 25 |
| B1 | Model HOS breaks? | Yes, simple model, toggle on |
| C4 | Sustained wind or gusts | Sustained (gusts shown) |
| D3 | Strict order vs tolerance | Round then strict |
| E1 | Heatmap variable | Risk, toggle to wind/precip |
| E2 | Slider hour 0 | Departure |
| F1 | Real deadline | ? |
