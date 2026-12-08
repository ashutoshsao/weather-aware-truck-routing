import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from backend.api.plan_store import get_heatmap_plan
from backend.domain.geometry import Coordinate
from backend.domain.risk import Forecast
from backend.providers.openmeteo import WeatherAtTime
from backend.providers.tomtom import Place, RouteOptions, RouteVertex, TomTomError, TruckRoute


_NOW = datetime(2026, 12, 8, 20, tzinfo=timezone.utc)
_ORIGIN = Coordinate(39.74, -104.99)
_DESTINATION = Coordinate(39.7, -105.5)


def _input(**overrides):
    return {
        "origin": {"label": "Denver, CO", "position": [-104.99, 39.74], "timeZone": "America/Denver"},
        "destination": {"label": "Idaho Springs, CO", "position": [-105.5, 39.7], "timeZone": "America/Denver"},
        "departureAt": "now",
        "cargoLbs": 42_000,
        **overrides,
    }


def _route(route_id, length, seconds):
    return TruckRoute(
        route_id, (_ORIGIN, _DESTINATION), length, seconds,
        (RouteVertex(_ORIGIN, 0, 0), RouteVertex(_DESTINATION, length, seconds)),
    )


class PlannerApiTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        mock_client = patch("backend.api.views._routing_client")
        self.routing = mock_client.start().return_value
        self.addCleanup(mock_client.stop)
        clock = patch("backend.api.views.timezone.now", return_value=_NOW)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        forecast = patch("backend.api.views._weather_client.weather_at", side_effect=self._weather_at)
        self.weather = forecast.start()
        self.addCleanup(forecast.stop)
        self.routing.plan_routes.return_value = RouteOptions((_route("route-1", 32000, 1600),))
        self.forecast_wind = 0

    def _weather_at(self, requests):
        matched = []
        self.weather_requests = list(requests)
        for coordinate, instant in self.weather_requests:
            wind = None if instant == _NOW + timedelta(seconds=1800) else self.forecast_wind
            matched.append(WeatherAtTime(Forecast(wind, 0, 0), None, _NOW))
        return tuple(matched)

    def post_plan(self, data):
        return self.client.post("/api/plan", data=data, content_type="application/json")

    def test_geocode_maps_places_in_map_coordinate_order(self):
        self.routing.search.return_value = (Place("Denver", _ORIGIN, "America/Denver"),)
        response = self.client.get("/api/geocode", {"q": " Denver "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"suggestions": [{
            "label": "Denver", "position": [-104.99, 39.74], "timeZone": "America/Denver",
        }]})
        self.routing.search.assert_called_once_with("Denver")
        self.routing.search.return_value = ()
        self.assertEqual(self.client.get("/api/geocode", {"q": "Denv"}).json(), {"suggestions": []})

    def test_validation_precedes_provider_calls_and_flattens_field_paths(self):
        invalid = _input(cargoLbs="42000", intervalMiles=10.0)
        invalid["origin"]["position"] = [True, 39.74]
        invalid["origin"]["timeZone"] = "Missing/Zone"
        response = self.post_plan(invalid)
        self.assertEqual(response.status_code, 400)
        error = response.json()["error"]
        self.assertEqual(error["code"], "invalid_input")
        self.assertEqual(set(error["fields"]), {
            "cargoLbs", "intervalMiles", "origin.position", "origin.timeZone",
        })
        malformed = self.client.post("/api/plan", data="{", content_type="application/json")
        self.assertEqual(malformed.status_code, 400)
        self.assertIn("body", malformed.json()["error"]["fields"])
        self.assertEqual(self.client.get("/api/geocode", {"q": "x"}).status_code, 400)
        self.assertEqual(self.post_plan(_input(cargoLbs=50_001)).status_code, 400)
        self.routing.plan_routes.assert_not_called()
        self.routing.search.assert_not_called()
        self.weather.assert_not_called()

    def test_now_plan_preserves_route_order_unknown_stretches_and_original_timestamp(self):
        partial = _route("route-1", 32000, 1800)
        complete = _route("route-2", 32000, 1600)
        self.routing.plan_routes.return_value = RouteOptions((partial, complete), "2 distinct truck routes found.")
        response = self.post_plan(_input())
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.clock.assert_called_once()
        origin, destination, departure, cargo = self.routing.plan_routes.call_args.args
        self.assertEqual((origin, destination, departure, cargo), (_ORIGIN, _DESTINATION, _NOW, 42_000))
        self.assertEqual(departure.utcoffset(), timedelta(hours=-7))
        self.assertEqual(self.weather_requests[0], (_ORIGIN, _NOW))
        self.assertEqual(body["departureAt"], "2026-12-08T20:00:00Z")
        self.assertEqual(body["departureUtcOffsetMinutes"], -420)
        self.assertEqual(body["intervalMiles"], 25)
        self.assertEqual([route["id"] for route in body["routes"]], ["route-1", "route-2"])
        self.assertEqual(body["recommendation"]["routeId"], "route-2")
        self.assertEqual(body["recommendation"]["rankedRouteIds"], ["route-2"])
        self.assertEqual(body["recommendation"]["partialRouteIds"], ["route-1"])
        first, second = body["routes"]
        self.assertEqual(first["segmentRiskLevels"], [None])
        self.assertEqual(first["checkpoints"][-1]["weather"]["windMph"], None)
        self.assertEqual(first["riskMiles"]["unknown"], first["distanceMiles"])
        self.assertEqual(first["forecastCoverage"], 0)
        self.assertIsNone(first["averageRisk"])
        self.assertEqual(second["segmentRiskLevels"], ["low"])
        self.assertEqual(second["geometry"], {"type": "LineString", "coordinates": [[-104.99, 39.74], [-105.5, 39.7]]})
        self.assertEqual(second["forecastFetchedAt"], "2026-12-08T20:00:00Z")
        self.assertEqual(second["riskMiles"]["severe"], 0)
        self.assertEqual(second["checkpoints"][0]["weather"]["windMph"], 0)

        saved = get_heatmap_plan(body["planId"])
        self.assertEqual((saved.departure_at, saved.cargo_lbs, saved.geometries), (
            _NOW, 42_000, (partial.geometry, complete.geometry),
        ))
        with patch("django.core.cache.backends.locmem.time.time", return_value=time.time() + 3601):
            self.assertIsNone(get_heatmap_plan(body["planId"]))

    def test_no_travel_is_a_valid_plan_without_a_recommendation(self):
        self.forecast_wind = 55
        body = self.post_plan(_input(cargoLbs=0)).json()
        self.assertEqual(body["routes"][0]["segmentRiskLevels"], ["no_travel"])
        self.assertIsNone(body["recommendation"]["routeId"])
        self.assertIn("No Travel", body["recommendation"]["warning"])

    def test_geometry_indices_follow_the_route_vertices_between_checkpoints(self):
        turn = Coordinate(39.8, -105.12)
        self.routing.plan_routes.return_value = RouteOptions((TruckRoute(
            "route-1", (_ORIGIN, turn, _DESTINATION), 64000, 4200,
            (RouteVertex(_ORIGIN, 0, 0), RouteVertex(turn, 12900, 760), RouteVertex(_DESTINATION, 64000, 4200)),
        ),))
        route = self.post_plan(_input()).json()["routes"][0]
        coordinates = route["geometry"]["coordinates"]
        self.assertEqual([point["geometryIndex"] for point in route["checkpoints"]], [0, 2, 3])
        self.assertEqual(coordinates[1], list(turn.geojson_position()))
        for point in route["checkpoints"]:
            self.assertEqual(coordinates[point["geometryIndex"]], point["position"])

    def test_scheduled_departure_preserves_offset_and_accepts_both_fall_folds(self):
        self.clock.return_value = datetime(2026, 10, 31, 12, tzinfo=timezone.utc)
        for offset, utc_hour in (("-06:00", "07"), ("-07:00", "08")):
            with self.subTest(offset=offset):
                scheduled = "2026-11-01T01:30:00" + offset
                response = self.post_plan(_input(departureAt=scheduled, cargoLbs=50_000, intervalMiles=50))
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["departureAt"], f"2026-11-01T{utc_hour}:30:00Z")
                departure = self.routing.plan_routes.call_args.args[2]
                self.assertEqual(departure.isoformat(), scheduled)

    def test_rejects_spring_gap_wrong_offset_naive_time_and_out_of_window(self):
        self.clock.return_value = datetime(2026, 3, 7, 12, tzinfo=timezone.utc)
        for timestamp in (
            "2026-03-08T02:30:00-07:00", "2026-03-08T02:30:00-06:00",
            "2026-03-08T12:00:00-07:00", "2026-03-08T12:00:00",
            "2026-03-06T12:00:00-07:00", "2026-03-15T12:00:00-06:00",
        ):
            with self.subTest(timestamp=timestamp):
                response = self.post_plan(_input(departureAt=timestamp))
                self.assertEqual(response.status_code, 400)
                self.assertIn("departureAt", response.json()["error"]["fields"])
        self.routing.plan_routes.assert_not_called()

    def test_provider_errors_have_stable_http_and_json_codes(self):
        for upstream, status, code in (
            ("no_route", 422, "no_route"),
            ("unmatched_location", 422, "unmatched_location"),
            ("invalid_response", 502, "routing_failed"),
            ("rate_limited", 503, "provider_rate_limited"),
            ("timeout", 504, "provider_timeout"),
        ):
            with self.subTest(code=code):
                self.routing.plan_routes.side_effect = TomTomError(upstream)
                response = self.post_plan(_input())
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)
        self.weather.assert_not_called()
