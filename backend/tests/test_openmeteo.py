import json
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest import TestCase
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from backend.domain.geometry import Coordinate
from backend.providers.openmeteo import OpenMeteoClient


_NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
_POINT = Coordinate(39.7392, -104.9903)


def payload(times, wind, *, gust=None, rain=None, showers=None, snow=None, snow_unit="inch"):
    return {
        "hourly_units": {
            "wind_speed_10m": "mp/h", "wind_gusts_10m": "mp/h", "rain": "inch",
            "showers": "inch", "snowfall": snow_unit,
        },
        "hourly": {
            "time": [int(time.timestamp()) for time in times],
            "wind_speed_10m": wind,
            "wind_gusts_10m": gust,
            "rain": rain,
            "showers": showers,
            "snowfall": snow,
        },
    }


class OpenMeteoTests(TestCase):
    def test_exact_hour_and_interpolation_use_different_time_rules(self):
        one = _NOW + timedelta(hours=1)
        two = one + timedelta(hours=1)
        response = payload(
            [one, two], [20, 35], gust=[None, 48], rain=[0, 0.2], showers=[0, 0.05],
            snow=[0, 2.54], snow_unit="cm",
        )
        calls = []

        def opener(url, *, timeout):
            calls.append(parse_qs(urlsplit(url).query))
            return BytesIO(json.dumps(response).encode())

        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW)
        a, b, c = client.weather_at([
            (_POINT, one), (_POINT, one + timedelta(minutes=20)), (_POINT, two),
        ])
        self.assertEqual((a.forecast.wind_mph, a.forecast.rain_in_per_hour, a.gust_mph), (20, 0, None))
        self.assertEqual((b.forecast.wind_mph, b.forecast.rain_in_per_hour, b.gust_mph), (25, 0.25, 48))
        self.assertEqual(b.forecast.snow_in_per_hour, 1)
        self.assertEqual(c.forecast.wind_mph, 35)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["wind_speed_unit"], ["mph"])
        self.assertEqual(calls[0]["precipitation_unit"], ["inch"])
        self.assertEqual(calls[0]["timeformat"], ["unixtime"])
        self.assertEqual(calls[0]["start_date"], calls[0]["end_date"])

    def test_cache_expiry_rounding_and_mixed_fetch_times_at_midnight(self):
        first_hour = _NOW + timedelta(hours=11)
        second_hour = first_hour + timedelta(hours=1)
        first_day = first_hour.date().isoformat()
        calls = []
        current_time = _NOW

        def opener(url, *, timeout):
            day = parse_qs(urlsplit(url).query)["start_date"][0]
            calls.append(day)
            readings = payload([first_hour], [20]) if day == first_day else payload([second_hour], [40])
            return BytesIO(json.dumps(readings).encode())

        client = OpenMeteoClient(opener=opener, clock=lambda: current_time)
        client.weather_at([(_POINT, first_hour)])
        current_time += timedelta(minutes=5)
        nearby = Coordinate(_POINT.latitude + 0.000001, _POINT.longitude)
        midnight_bracket = (nearby, first_hour + timedelta(minutes=30))
        matched, = client.weather_at([midnight_bracket])
        self.assertEqual(matched.forecast.wind_mph, 30)
        self.assertEqual(matched.fetched_at, _NOW)
        self.assertEqual(calls, [first_day, second_hour.date().isoformat()])
        current_time += timedelta(minutes=10)
        refreshed, = client.weather_at([midnight_bracket])
        self.assertEqual(refreshed.fetched_at, _NOW + timedelta(minutes=5))
        self.assertEqual(calls[-1], first_day)
        self.assertEqual(len(calls), 3)

    def test_rate_limited_batch_does_not_erase_other_locations(self):
        calls = []

        def opener(url, *, timeout):
            locations = parse_qs(urlsplit(url).query)["longitude"][0].split(",")
            calls.append(locations)
            if len(locations) == 50:
                raise HTTPError(url, 429, "rate limit", {}, BytesIO())
            response = payload([_NOW], [0], rain=[0.4], showers=[None], snow=[0])
            return BytesIO(json.dumps(response).encode())

        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW, sleep=lambda _: None)
        points = [Coordinate(39, -105 + index / 100) for index in range(51)]
        matched = client.weather_at((point, _NOW) for point in points)
        self.assertEqual(sorted(map(len, calls)), [1, 50, 50, 50])
        self.assertTrue(all(item.fetched_at is None for item in matched[:50]))
        self.assertEqual(matched[-1].forecast.wind_mph, 0)
        self.assertIsNone(matched[-1].forecast.rain_in_per_hour)
        self.assertEqual(matched[-1].forecast.snow_in_per_hour, 0)

    def test_transient_failure_is_retried_before_marking_weather_unknown(self):
        attempts = []

        def opener(url, *, timeout):
            attempts.append(url)
            if len(attempts) == 1:
                raise TimeoutError("slow upstream")
            response = payload([_NOW], [30], rain=[0], showers=[0], snow=[0])
            return BytesIO(json.dumps(response).encode())

        delays = []
        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW, sleep=delays.append)
        (reading,) = client.weather_at([(_POINT, _NOW)])
        self.assertEqual(len(attempts), 2)
        self.assertEqual(delays, [1.0])
        self.assertEqual(reading.forecast.wind_mph, 30)

    def test_trip_spanning_midnight_uses_one_multi_day_request(self):
        urls = []
        before, after = _NOW.replace(hour=23), _NOW.replace(hour=23) + timedelta(hours=2)

        def opener(url, *, timeout):
            urls.append(parse_qs(urlsplit(url).query))
            times = [before + timedelta(hours=offset) for offset in range(3)]
            response = payload(times, [10, 20, 30], rain=[0] * 3, showers=[0] * 3, snow=[0] * 3)
            return BytesIO(json.dumps(response).encode())

        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW, sleep=lambda _: None)
        first, second = client.weather_at([(_POINT, before), (_POINT, after)])
        self.assertEqual(len(urls), 1)
        self.assertEqual((urls[0]["start_date"], urls[0]["end_date"]), (["2026-12-08"], ["2026-12-09"]))
        self.assertEqual((first.forecast.wind_mph, second.forecast.wind_mph), (10, 30))

    def test_client_error_is_not_retried(self):
        attempts = []

        def opener(url, *, timeout):
            attempts.append(url)
            raise HTTPError(url, 400, "bad request", {}, BytesIO())

        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW, sleep=lambda _: None)
        (reading,) = client.weather_at([(_POINT, _NOW)])
        self.assertEqual(len(attempts), 1)
        self.assertIsNone(reading.fetched_at)

    def test_multi_location_results_preserve_request_order_and_missing_bracket(self):
        def opener(url, *, timeout):
            response = [payload([_NOW], [20]), payload([_NOW], [30])]
            return BytesIO(json.dumps(response).encode())

        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW)
        other = Coordinate(40, -105)
        readings = client.weather_at([(_POINT, _NOW), (other, _NOW), (_POINT, _NOW + timedelta(minutes=10))])
        self.assertEqual([item.forecast.wind_mph for item in readings], [20, 30, None])

    def test_future_beyond_provider_horizon_yields_unknown_without_a_request(self):
        def opener(url, *, timeout):
            self.fail("No request expected outside the forecast horizon")

        client = OpenMeteoClient(opener=opener, clock=lambda: _NOW)
        reading, = client.weather_at([(_POINT, _NOW + timedelta(days=16))])
        self.assertIsNone(reading.forecast.wind_mph)
        self.assertIsNone(reading.fetched_at)
