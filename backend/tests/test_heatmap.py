from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import SimpleTestCase

from backend.api.plan_store import HeatmapPlan, save_heatmap_plan
from backend.domain.geometry import Coordinate
from backend.domain.risk import Forecast
from backend.providers.openmeteo import WeatherAtTime
from backend.services.heatmap import build_heatmap, corridor_grid


_NOW = datetime(2026, 3, 8, 8, tzinfo=timezone.utc)
_GEOMETRY = (Coordinate(39.74, -104.99), Coordinate(39.74, -104.98))


class HeatmapGridTests(TestCase):
    def test_grid_is_regular_and_deduplicates_shared_route_geometry(self):
        points, spacing = corridor_grid((_GEOMETRY,))
        self.assertEqual(spacing, 15)
        self.assertTrue(points)
        self.assertEqual(len(points), len(set(points)))
        self.assertEqual(corridor_grid((_GEOMETRY, tuple(reversed(_GEOMETRY)))), (points, spacing))

    def test_long_corridor_increases_spacing_to_keep_the_point_cap(self):
        points, spacing = corridor_grid(((Coordinate(40, -124), Coordinate(40, -73)),))
        self.assertLessEqual(len(points), 200)
        self.assertGreater(len(points), 20)
        self.assertGreater(spacing, 15)

    def test_dateline_corridor_stays_near_the_route(self):
        points, spacing = corridor_grid(((Coordinate(52, 179.8), Coordinate(52, -179.8)),))
        self.assertEqual(spacing, 15)
        self.assertTrue(any(point.longitude > 179 for point in points))
        self.assertTrue(any(point.longitude < -179 for point in points))
        self.assertTrue(all(abs(point.longitude) > 179 for point in points))

    def test_half_hour_frames_cross_a_clock_change_and_apply_existing_risk_rules(self):
        zone = ZoneInfo("America/Denver")
        departure = datetime(2026, 3, 8, 1, 30, tzinfo=zone)
        requested = []

        class WeatherClient:
            def weather_at(self, requests):
                requested.extend(requests)
                return tuple(
                    WeatherAtTime(Forecast(None if index % 49 == 1 else 40, 0, 0), None, _NOW)
                    for index in range(len(requested))
                )

        result = build_heatmap((_GEOMETRY,), departure, 42_000, WeatherClient())
        first_point = result.points[0]
        self.assertEqual(requested[0], (first_point, datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc)))
        self.assertEqual(requested[1][1].astimezone(zone).strftime("%H:%M"), "03:30")
        self.assertEqual(requested[48][1] - requested[0][1], timedelta(hours=48))
        self.assertEqual(len(requested), len(result.points) * 49)
        self.assertEqual(result.values[0], (3, None, *([3] * 47)))
        self.assertEqual(result.fetched_at, _NOW)


class HeatmapApiTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.plan_id = save_heatmap_plan(HeatmapPlan(_NOW + timedelta(minutes=30), 35_000, (_GEOMETRY,)))
        self.url = f"/api/heatmap/{self.plan_id}"

    def test_complete_frames_are_reused_and_zeroes_are_preserved(self):
        def weather(requests):
            return tuple(WeatherAtTime(Forecast(0, 0, 0), None, _NOW) for _ in requests)

        with patch("backend.api.views._weather_client.weather_at", side_effect=weather) as provider:
            with patch("backend.api.views.timezone.now", return_value=_NOW + timedelta(minutes=1)):
                first = self.client.get(self.url)
                second = self.client.get(self.url)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), second.json())
        provider.assert_called_once()
        body = first.json()
        self.assertEqual(body["planId"], self.plan_id)
        self.assertEqual(body["startsAt"], "2026-03-08T08:30:00Z")
        self.assertEqual((body["frameCount"], body["stepSeconds"]), (49, 3600))
        self.assertEqual(body["forecastFetchedAt"], "2026-03-08T08:00:00Z")
        self.assertEqual(len(body["points"]), len(body["values"]))
        self.assertTrue(all(row == [0] * 49 for row in body["values"]))
        self.assertTrue(all(lon < 0 < lat for lon, lat in body["points"]))

    def test_partial_and_empty_forecasts_can_be_retried(self):
        def partial(requests):
            return tuple(
                WeatherAtTime(Forecast(30, 0, 0) if index == 0 else Forecast(), None, _NOW)
                for index, _ in enumerate(requests)
            )

        def empty(requests):
            return tuple(WeatherAtTime(Forecast(), None, None) for _ in requests)

        with patch("backend.api.views._weather_client.weather_at", side_effect=partial) as provider:
            response = self.client.get(self.url)
            provider.side_effect = empty
            retry = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["values"][0][:2], [1, None])
        self.assertEqual(retry.status_code, 200)
        self.assertIsNone(retry.json()["forecastFetchedAt"])
        self.assertTrue(all(row == [None] * 49 for row in retry.json()["values"]))

    def test_cached_grids_cannot_be_used_after_the_plan_expires(self):
        cache.set(f"heatmap-result:{self.plan_id}", {"stale": True})
        cache.delete(f"heatmap-plan:{self.plan_id}")
        with patch("backend.api.views._weather_client.weather_at") as provider:
            for url in (self.url, "/api/heatmap/invalid-plan"):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["error"]["code"], "plan_not_found")
            provider.assert_not_called()
