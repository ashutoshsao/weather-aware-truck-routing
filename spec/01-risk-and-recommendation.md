# 01 · Weather risk and route recommendation

**Status** — Approved and implemented in `backend/domain/risk.py`

Given routes with ordered checkpoints and a weather forecast at each checkpoint’s estimated arrival time, score each checkpoint, total the miles at each risk level, and explain which route ranks first. This spec takes arrival-time weather as input. Routing, ETA calculation, forecast retrieval, and the heatmap have their own specs.

## Checkpoint risk

The input is cargo weight in pounds and, for each checkpoint, cumulative route distance and its arrival-time sustained wind, liquid rain rate, and snowfall depth rate. Forecast inputs are already converted to the units below. Gusts may be displayed separately. Cargo weight only changes wind risk.

| Level | Score | Wind (mph) | Rain (in/hr) | Snowfall depth (in/hr) |
|---|---:|---|---|---|
| Low | 0 | <25 | <0.10 | <0.50 |
| Moderate | 1 | ≥25 and <35 | ≥0.10 and <0.25 | ≥0.50 and <1.00 |
| High | 2 | ≥35 and <45 | ≥0.25 and <0.50 | ≥1.00 and <2.00 |
| Severe | 3 | ≥45 and <55 | ≥0.50 and ≤1.00 | ≥2.00 and ≤3.00 |
| No Travel | 4 | ≥55 | >1.00 | >3.00 |

- Wind from 45 up to 55 mph becomes No Travel when cargo exceeds 30,000 lb.
- Wind from 35 up to 45 mph becomes Severe when cargo exceeds 40,000 lb.
- Take the highest of the three resulting levels. Include every factor tied for highest so the result is explainable. For example, 40 mph sustained wind with 42,000 lb of cargo is Severe when rain and snow are Low.
- If any of the three weather inputs is missing, that checkpoint’s overall level is unknown. Preserve the available weather readings for display.

## Route risk miles

Use the difference in cumulative route distance between adjacent checkpoints as the segment length. Assign that whole length to the higher endpoint level when both endpoints have weather. If either is unknown, count the segment as unknown miles. Report miles at all five risk levels, unknown miles, and forecast coverage. The sum of those six buckets equals route distance.

Average risk is the sum of each scored segment’s miles multiplied by its level score, divided by total scored miles. Return no average when zero miles are scored. For example, a 25-mile Severe segment plus a 5-mile Moderate segment yields `(25 × 3 + 5 × 1) / 30 = 2.67` for display.

## Recommendation

Compare routes with complete segment coverage in the following order. Move to the next criterion only on a tie.

1. Fewest No Travel miles.
2. Fewest Severe miles.
3. Fewest High miles.
4. Lowest distance-weighted average risk.
5. Shortest estimated trip duration.
6. Original provider order for an exact tie. Describe such routes as tied on the comparison criteria.

Use full precision for the comparison and round displayed values. If a small difference decides the result, the explanation should use enough precision to show it. This keeps the stated order meaningful even when a route has a fraction of a mile of No Travel exposure. For instance, a route with 0 No Travel miles and 12 Severe miles ranks ahead of one with 0.3 No Travel miles and 0 Severe miles.

Explain the winner using the first criterion that differs from the runner-up. If only one route has complete coverage, say so. Show partial routes with the extent of missing forecasts and exclude them from the recommendation. If all routes are partial, show their summaries and say that forecast coverage was insufficient to recommend a route. If the top-ranked route has No Travel miles, show the ranking with a prominent warning and withhold the recommendation.

When the UI shows a recommendation, label it “Recommended based on forecast” and show when the forecast was fetched. The weather provider and API specs will define how that timestamp is carried through, including when a plan uses cached forecast data.

## Acceptance checks

- Exercise every threshold at the exact value and just below and above it, including decimal wind speeds and the inclusive upper ends for Severe rain and snow.
- Exercise exactly 30,000 and 40,000 lb and just above each, with wind in the applicable band. Verify that the overrides affect wind only.
- Verify the highest level, tied factors, and missing input handling.
- Verify actual segment lengths, including a shorter last segment, unknown-mile accounting, and a distance-weighted average.
- Verify each ranking criterion independently, including fractional No Travel and Severe miles and exact ties. Check that the explanation matches the deciding comparison.
- Verify that missing forecasts cannot give a route an advantage and that a top-ranked route with No Travel miles produces a warning without a recommendation.
