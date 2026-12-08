import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest import TestCase
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlsplit

from backend.domain.geometry import Coordinate
from backend.providers.tomtom import TomTomClient, TomTomError


ORIGIN = Coordinate(39, -105)
DESTINATION = Coordinate(39, -104.97)
DEPARTURE = datetime(2026, 12, 9, 8, tzinfo=timezone(timedelta(hours=-7)))
KEY = "fixture-key"


def route_payload(points=None, length=3000, seconds=300):
    if points is None:
        points = ((39, -105), (39, -104.99), (39, -104.97))
    return {
        "summary": {"lengthInMeters": length, "travelTimeInSeconds": seconds},
        "legs": [{"points": [{"latitude": lat, "longitude": lon} for lat, lon in points]}],
        "progress": [
            {"pointIndex": 0, "distanceInMeters": 0, "travelTimeInSeconds": 0},
            {"pointIndex": len(points) - 1, "distanceInMeters": length, "travelTimeInSeconds": seconds},
        ],
    }


def http_error(status, code=None):
    body = json.dumps({"detailedError": {"code": code}}).encode()
    return HTTPError(f"https://api.tomtom.com/example?key={KEY}", status, "error", {}, BytesIO(body))


class FixtureOpener:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def __call__(self, url, *, timeout):
        self.requests.append(urlsplit(url))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return BytesIO(json.dumps(response).encode())


class TomTomSearchTests(TestCase):
    def test_escapes_query_and_keeps_suggestion_labels_and_time_zone(self):
        address = {"freeformAddress": "100 Main St, Denver, CO"}
        result = {
            "address": address,
            "position": {"lat": 39.73, "lon": -104.98},
            "poi": {"name": "Depot"},
            "timeZone": {"ianaId": "America/Denver"},
        }
        second = {**result, "address": {"freeformAddress": "100 Main St, Boulder, CO"}, "timeZone": None}
        opener = FixtureOpener({"results": [result, second]}, {"results": []})
        client = TomTomClient(KEY, opener=opener)
        places = client.search(" Dépot / Main #1? ")
        self.assertEqual(unquote(opener.requests[0].path), "/search/2/search/Dépot / Main #1?.json")
        self.assertIn("%2F", opener.requests[0].path)
        self.assertIn("%3F", opener.requests[0].path)
        params = parse_qs(opener.requests[0].query)
        self.assertEqual(params["typeahead"], ["true"])
        self.assertEqual(params["countrySet"], ["US"])
        self.assertEqual(params["timeZone"], ["iana"])
        self.assertEqual(places[0].label, "Depot, 100 Main St, Denver, CO")
        self.assertEqual(places[0].coordinate.geojson_position(), (-104.98, 39.73))
        self.assertEqual(places[0].time_zone, "America/Denver")
        self.assertIn("Boulder", places[1].label)
        self.assertIsNone(places[1].time_zone)
        self.assertEqual(client.search("nobody"), ())
        self.assertNotIn(KEY, repr(places))


class TomTomRoutingTests(TestCase):
    def plan(self, opener):
        return TomTomClient(KEY, opener=opener).plan_routes(ORIGIN, DESTINATION, DEPARTURE, 42_000)

    def test_three_candidates_on_first_request_and_sparse_progress(self):
        opener = FixtureOpener({"routes": [
            route_payload(),
            route_payload(((39, -105), (39.01, -104.99), (39, -104.97)), length=3800),
            route_payload(((39, -105), (38.99, -104.99), (39, -104.97)), length=3800),
        ]})
        result = self.plan(opener)
        self.assertEqual([route.id for route in result.routes], ["route-1", "route-2", "route-3"])
        self.assertIsNone(result.notice)
        self.assertEqual(len(opener.requests), 1)
        call = opener.requests[0]
        self.assertEqual(call.path, "/routing/1/calculateRoute/39,-105:39,-104.97/json")
        params = parse_qs(call.query)
        self.assertEqual(params["travelMode"], ["truck"])
        self.assertEqual(params["vehicleCommercial"], ["true"])
        self.assertEqual(params["traffic"], ["true"])
        self.assertEqual(params["vehicleWeight"], ["34927"])
        self.assertEqual(params["departAt"], ["2026-12-09T08:00:00-07:00"])
        self.assertEqual(params["extendedRouteRepresentation"], ["distance", "travelTime"])
        self.assertEqual(params["maxAlternatives"], ["2"])
        self.assertEqual(params["alternativeType"], ["anyRoute"])
        start, middle, end = result.routes[0].vertices
        self.assertEqual(start.coordinate, ORIGIN)
        self.assertAlmostEqual(middle.distance_meters, 1000, places=2)
        self.assertAlmostEqual(middle.driving_seconds, 100, places=2)
        self.assertEqual(end.coordinate, DESTINATION)
        self.assertEqual((end.distance_meters, end.driving_seconds), (3000, 300))

    def test_fallback_filters_resampled_routes_and_keeps_short_detour(self):
        base = route_payload(((39, -105), (39, -104.97)))
        duplicate = route_payload(((39, -105), (39.00005, -104.99), (39, -104.97)))
        short_detour = route_payload((
            (39, -105), (39, -104.989), (39.00035, -104.988),
            (39, -104.987), (39, -104.97),
        ))
        opener = FixtureOpener(
            {"routes": [base]}, {"routes": [duplicate]}, {"routes": [short_detour]},
        )
        result = self.plan(opener)
        self.assertEqual(result.notice, "2 distinct truck routes found.")
        self.assertEqual([len(route.geometry) for route in result.routes], [2, 5])
        params = [parse_qs(call.query) for call in opener.requests]
        self.assertEqual([item["routeType"] for item in params], [["fastest"], ["short"], ["eco"]])
        self.assertEqual([item["maxAlternatives"] for item in params], [["2"], ["0"], ["0"]])
        for item in params:
            self.assertEqual(item["vehicleWeight"], ["34927"])
            self.assertEqual(item["departAt"], ["2026-12-09T08:00:00-07:00"])
            self.assertEqual(item["extendedRouteRepresentation"], ["distance", "travelTime"])

    def test_fallback_timeout_preserves_primary_route(self):
        route = route_payload()
        opener = FixtureOpener({"routes": [route]}, TimeoutError(), {"routes": [route]})
        result = self.plan(opener)
        self.assertEqual(len(result.routes), 1)
        self.assertEqual(result.notice, "1 distinct truck route found.")

    def test_invalid_candidates_are_discarded_and_distinct_from_no_route(self):
        route = route_payload()
        bad_index = deepcopy(route)
        bad_index["progress"][-1]["pointIndex"] = 9
        bad_summary = deepcopy(route)
        bad_summary["summary"]["travelTimeInSeconds"] = 999
        bad_location = route_payload(((39, -105), (91, -104.97)))
        for candidate in (bad_index, bad_summary, bad_location):
            with self.subTest(candidate=candidate):
                with self.assertRaises(TomTomError) as raised:
                    self.plan(FixtureOpener({"routes": [candidate]}))
                self.assertEqual(raised.exception.code, "invalid_response")
        result = self.plan(FixtureOpener({"routes": [bad_index, route]}, {"routes": []}, {"routes": []}))
        self.assertEqual(len(result.routes), 1)

    def test_maps_provider_failures_without_leaking_url_or_key(self):
        cases = (
            ({"routes": []}, "no_route"),
            (http_error(400, "NO_ROUTE_FOUND"), "no_route"),
            (http_error(400, "MAP_MATCHING_FAILURE"), "unmatched_location"),
            (http_error(429), "rate_limited"),
            (URLError(TimeoutError()), "timeout"),
        )
        for response, expected in cases:
            with self.subTest(code=expected):
                opener = FixtureOpener(response)
                with self.assertRaises(TomTomError) as raised:
                    self.plan(opener)
                self.assertEqual(raised.exception.code, expected)
                self.assertNotIn(KEY, str(raised.exception))
                self.assertEqual(len(opener.requests), 1)

    def test_rejects_departure_without_offset_before_calling_provider(self):
        opener = FixtureOpener()
        with self.assertRaisesRegex(ValueError, "time zone"):
            TomTomClient(KEY, opener=opener).plan_routes(
                ORIGIN, DESTINATION, DEPARTURE.replace(tzinfo=None), 42_000,
            )
        self.assertEqual(opener.requests, [])
