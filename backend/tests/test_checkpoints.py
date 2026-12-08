from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from zoneinfo import ZoneInfo

from backend.domain.geometry import Coordinate
from backend.domain.risk import Forecast, RiskLevel
from backend.providers.openmeteo import WeatherAtTime
from backend.providers.tomtom import RouteVertex, TruckRoute
from backend.services.checkpoints import assess_route_weather, sample_checkpoints


def route(route_id, *points):
    vertices = tuple(
        RouteVertex(Coordinate(39, longitude), float(Decimal(str(miles)) * Decimal("1609.344")), seconds)
        for miles, longitude, seconds in points
    )
    last = vertices[-1]
    return TruckRoute(
        route_id, tuple(vertex.coordinate for vertex in vertices),
        last.distance_meters, last.driving_seconds, vertices,
    )


_DEPARTURE = datetime(2026, 12, 8, 22, tzinfo=timezone(timedelta(hours=-7)))


class CheckpointTests(TestCase):
    def test_spacing_and_destination_for_each_interval(self):
        legs = (
            (100, 10, list(range(0, 101, 10))),
            (100, 25, [0, 25, 50, 75, 100]),
            (92, 25, [0, 25, 50, 75, 92]),
            (100, 50, [0, 50, 100]),
            (12, 50, [0, 12]),
        )
        for miles, interval, expected in legs:
            with self.subTest(miles=miles, interval=interval):
                points = sample_checkpoints(route("A", (0, -105, 0), (miles, -104, 5400)), _DEPARTURE, interval)
                self.assertEqual([point.distance_miles for point in points], expected)
                self.assertEqual(points[-1].driving_seconds, 5400)
        with self.assertRaises(ValueError):
            sample_checkpoints(route("A", (0, -105, 0), (100, -104, 5400)), _DEPARTURE, 15)

    def test_interpolation_uses_local_speed_and_first_arrival_at_same_distance(self):
        truck_route = route("A", (0, -105, 0), (25, -104.75, 3600), (25, -104.75, 4500), (75, -104.25, 6300))
        points = sample_checkpoints(truck_route, _DEPARTURE)
        self.assertEqual([point.driving_seconds for point in points], [0, 3600, 5400, 6300])
        self.assertEqual(points[2].coordinate.longitude, -104.5)
        self.assertEqual(points[0].eta, datetime(2026, 12, 9, 5, tzinfo=timezone.utc))

    def test_utc_arithmetic_across_the_spring_clock_change(self):
        zone = ZoneInfo("America/Denver")
        start = datetime(2026, 3, 8, 1, 30, tzinfo=zone)
        points = sample_checkpoints(route("A", (0, -105, 0), (25, -104, 3600)), start)
        self.assertEqual(points[-1].eta, datetime(2026, 3, 8, 9, 30, tzinfo=timezone.utc))
        self.assertEqual(points[-1].eta.astimezone(zone).hour, 3)

    def test_service_passes_eta_forecasts_to_risk_and_preserves_route_data(self):
        route_a = route("A", (0, -105, 0), (25, -104, 3600))
        route_b = route("B", (0, -105, 0), (30, -103, 1800))
        oldest = _DEPARTURE.astimezone(timezone.utc)

        class WeatherClient:
            def weather_at(self, requests):
                self.requests = list(requests)
                return tuple(
                    WeatherAtTime(Forecast(wind, 0, 0), None, fetched)
                    for wind, fetched in ((0, oldest), (40, oldest + timedelta(minutes=1)), (0, oldest), (None, None))
                )

        client = WeatherClient()
        result = assess_route_weather((route_a, route_b), _DEPARTURE, 42_000, client, 50)
        self.assertEqual(client.requests[1], (route_a.geometry[-1], oldest + timedelta(hours=1)))
        self.assertEqual(result.routes[0].fetched_at, oldest)
        self.assertEqual(result.routes[0].route, route_a)
        self.assertEqual(result.recommendation.recommended_route.miles_by_level[RiskLevel.SEVERE], 25)
        self.assertEqual(result.recommendation.partial_routes[0].unknown_miles, 30)
