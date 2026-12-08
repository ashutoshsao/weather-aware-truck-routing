from decimal import Decimal
from unittest import TestCase

from backend.domain.risk import (
    Checkpoint,
    Forecast,
    RiskLevel,
    Route,
    assess_route,
    recommend_route,
    score_checkpoint,
)


def checkpoint(mile, *, wind=0, rain=0, snow=0):
    return Checkpoint(mile, Forecast(wind, rain, snow))


def uniform_route(route_id, miles, *, wind=0, seconds=3600):
    return Route(route_id, seconds, (checkpoint(0, wind=wind), checkpoint(miles, wind=wind)))


class CheckpointRiskTests(TestCase):
    def test_threshold_boundaries(self):
        boundaries = {
            "wind": ((25, 0, 1), (35, 1, 2), (45, 2, 3), (55, 3, 4)),
            "rain": ((0.10, 0, 1), (0.25, 1, 2), (0.50, 2, 3), (1.00, 3, 3)),
            "snow": ((0.50, 0, 1), (1.00, 1, 2), (2.00, 2, 3), (3.00, 3, 3)),
        }
        for factor, thresholds in boundaries.items():
            for value, below, at in thresholds:
                above = 4 if below == at else at
                for reading, expected in ((value - 0.001, below), (value, at), (value + 0.001, above)):
                    with self.subTest(factor=factor, reading=reading):
                        point = checkpoint(0, **{factor: reading})
                        self.assertEqual(score_checkpoint(point, 0).level, RiskLevel(expected))

    def test_load_overrides_are_strict_and_limited_to_their_wind_bands(self):
        cases = (
            (45, 29_999.9, RiskLevel.SEVERE),
            (45, 30_000, RiskLevel.SEVERE),
            (45, 30_000.1, RiskLevel.NO_TRAVEL),
            (40, 39_999.9, RiskLevel.HIGH),
            (40, 40_000, RiskLevel.HIGH),
            (40, 40_000.1, RiskLevel.SEVERE),
            (34.999, 42_000, RiskLevel.MODERATE),
            (55, 0, RiskLevel.NO_TRAVEL),
        )
        for wind, cargo, expected in cases:
            with self.subTest(wind=wind, cargo=cargo):
                self.assertEqual(score_checkpoint(checkpoint(0, wind=wind), cargo).level, expected)
        rain_and_snow = checkpoint(0, rain=0.25, snow=1)
        self.assertEqual(score_checkpoint(rain_and_snow, 42_000).level, RiskLevel.HIGH)

    def test_exposes_all_tied_factors_but_excludes_lower_levels(self):
        point = checkpoint(0, wind=40, rain=0.6, snow=1)
        score = score_checkpoint(point, 42_000)
        self.assertEqual(score.level, RiskLevel.SEVERE)
        self.assertEqual(score.factors, ("wind", "rain"))

    def test_missing_readings_preserve_available_weather(self):
        for factor in ("wind", "rain", "snow"):
            with self.subTest(factor=factor):
                point = checkpoint(25, **{factor: None})
                result = score_checkpoint(point, 0)
                self.assertIsNone(result.level)
                self.assertEqual(result.factors, ())
                self.assertEqual(result.checkpoint, point)


class RouteRiskTests(TestCase):
    def test_counts_actual_segment_lengths_and_weights_average_by_miles(self):
        route = Route("A", 3600, (checkpoint(0, wind=48), checkpoint(25), checkpoint(30, wind=25)))
        score = assess_route(route, 0)
        self.assertEqual(score.miles_by_level[RiskLevel.SEVERE], 25)
        self.assertEqual(score.miles_by_level[RiskLevel.MODERATE], 5)
        self.assertEqual(sum(score.miles_by_level.values()), 30)
        self.assertEqual(score.coverage, 1)
        self.assertEqual(score.average_risk, Decimal(80) / 30)

    def test_unknown_endpoint_affects_both_adjacent_segments(self):
        route = Route(
            "A", 3600, (checkpoint(0), checkpoint(25, snow=None), checkpoint(50), checkpoint(100))
        )
        score = assess_route(route, 0)
        self.assertEqual(score.unknown_miles, 50)
        self.assertEqual(score.miles_by_level[RiskLevel.LOW], 50)
        self.assertEqual(score.coverage, Decimal("0.5"))
        self.assertEqual(score.average_risk, 0)

    def test_no_scored_miles_gives_no_average(self):
        score = assess_route(uniform_route("A", 25, wind=None), 0)
        self.assertEqual(score.unknown_miles, 25)
        self.assertEqual(score.coverage, 0)
        self.assertIsNone(score.average_risk)

    def test_rejects_unordered_checkpoints(self):
        route = Route("A", 3600, (checkpoint(0), checkpoint(10), checkpoint(5)))
        with self.assertRaisesRegex(ValueError, "route order"):
            assess_route(route, 0)


class RecommendationTests(TestCase):
    def test_each_ranking_criterion_and_explanation(self):
        cases = (
            (uniform_route("A", 12, wind=45), uniform_route("B", 0.3, wind=55), "No Travel"),
            (uniform_route("A", 12, wind=35), uniform_route("B", 0.3, wind=45), "Severe"),
            (uniform_route("A", 12, wind=25), uniform_route("B", 0.3, wind=35), "High"),
            (uniform_route("A", 12), uniform_route("B", 12, wind=25, seconds=60), "average risk"),
            (uniform_route("A", 12, seconds=3599), uniform_route("B", 12), "faster"),
        )
        for first, second, criterion in cases:
            with self.subTest(criterion=criterion):
                result = recommend_route((second, first), 0)
                self.assertEqual(tuple(item.route for item in result.ranked_routes), (first, second))
                self.assertEqual(result.recommended_route, result.ranked_routes[0])
                self.assertIn(criterion, result.explanation)

    def test_explanations_use_readable_units(self):
        faster = recommend_route(
            (uniform_route("B", 12, seconds=9060), uniform_route("A", 12, seconds=3600)), 0
        )
        self.assertEqual(
            faster.explanation,
            "1 h 31 min faster than the next-best route, with the same weather risk.",
        )
        safer = recommend_route((uniform_route("B", 12, wind=35), uniform_route("A", 12)), 0)
        self.assertEqual(safer.explanation, "12 miles less High driving than the next-best route.")
        self.assertNotIn("e+", faster.explanation + safer.explanation)

    def test_small_deciding_differences_stay_visible(self):
        sliver = recommend_route((uniform_route("B", 0.3, wind=35), uniform_route("A", 0.3)), 0)
        self.assertEqual(sliver.explanation, "0.3 miles less High driving than the next-best route.")
        near = recommend_route(
            (
                Route("B", 3600, (checkpoint(0), checkpoint(99.9), checkpoint(100, wind=25))),
                Route("A", 7200, (checkpoint(0), checkpoint(99.95), checkpoint(100, wind=25))),
            ),
            0,
        )
        self.assertEqual(near.ranked_routes[0].route.id, "A")
        self.assertIn("(0.000 vs 0.001 on a 0–4 scale)", near.explanation)

    def test_equal_decimal_segments_remain_tied(self):
        split = Route("A", 3600, (checkpoint(0), checkpoint(0.1), checkpoint(0.3, wind=45)))
        same_miles = Route("B", 3600, (checkpoint(0, wind=45), checkpoint(0.2), checkpoint(0.3)))
        result = recommend_route((same_miles, split), 0)
        self.assertEqual(result.ranked_routes[0].route, same_miles)
        self.assertIn("Tied", result.explanation)

    def test_partial_routes_are_visible_but_ineligible(self):
        complete = uniform_route("A", 30, wind=45)
        partial = uniform_route("B", 25, wind=None)
        result = recommend_route((partial, complete), 0)
        self.assertEqual(result.ranked_routes[0].route, complete)
        self.assertEqual(result.partial_routes[0].route, partial)
        self.assertEqual(result.recommended_route.route, complete)
        self.assertIn("only route", result.explanation)

        result = recommend_route((partial,), 0)
        self.assertIsNone(result.recommended_route)
        self.assertEqual(result.ranked_routes, ())
        self.assertIn("insufficient", result.explanation)

    def test_all_ranked_routes_with_no_travel_miles_trigger_warning(self):
        first = uniform_route("A", 0.3, wind=55)
        second = uniform_route("B", 1, wind=55)
        result = recommend_route((second, first), 0)
        self.assertEqual(result.ranked_routes[0].route, first)
        self.assertIsNone(result.recommended_route)
        self.assertIn("No Travel", result.warning)
