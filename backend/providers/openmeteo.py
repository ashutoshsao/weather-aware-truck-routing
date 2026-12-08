"""Fetch hourly forecast slices and resolve weather for a location and instant."""

from __future__ import annotations

import json
import logging
from collections import OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from http.client import HTTPException
from math import isfinite
from threading import Lock
from time import sleep as _sleep
from typing import Iterable
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from backend.domain.geometry import Coordinate
from backend.domain.risk import Forecast


_API_URL = "https://api.open-meteo.com/v1/forecast"
_HOUR = timedelta(hours=1)
_CACHE_TTL = timedelta(minutes=15)
_CACHE_SIZE = 4096
_BATCH_SIZE = 50
# Seconds before the 2nd and 3rd attempts. Open-Meteo's free tier limits calls per minute,
# so a 429 needs a real pause rather than an immediate retry.
_RETRY_DELAYS = (1.0, 3.0)
_MAX_PARALLEL_BATCHES = 2
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_VARIABLES = ("wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall")
_INCH_UNITS = {"inch", "in", "inches"}
_CM_PER_INCH = Decimal("2.54")
_MM_PER_INCH = Decimal("25.4")

_logger = logging.getLogger(__name__)

ForecastRequest = tuple[Coordinate, datetime]
DayKey = tuple[Coordinate, date]


@dataclass(frozen=True)
class WeatherAtTime:
    forecast: Forecast
    gust_mph: float | None
    fetched_at: datetime | None


@dataclass(frozen=True)
class _HourWeather:
    wind: Decimal | None = None
    gust: Decimal | None = None
    rain: Decimal | None = None
    showers: Decimal | None = None
    snow: Decimal | None = None


@dataclass(frozen=True)
class _ForecastDay:
    hours: dict[int, _HourWeather]
    fetched_at: datetime


_EMPTY_HOUR = _HourWeather()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _bracket(instant: datetime) -> tuple[datetime, datetime]:
    if instant.utcoffset() is None:
        raise ValueError("Forecast time must include a time zone or UTC offset")
    utc = instant.astimezone(timezone.utc)
    lower = utc.replace(minute=0, second=0, microsecond=0)
    return lower, lower if lower == utc else lower + _HOUR


def _rounded(coordinate: Coordinate) -> Coordinate:
    return Coordinate(round(coordinate.latitude, 5), round(coordinate.longitude, 5))


def _unit_divisor(variable: str, unit: object) -> Decimal | None:
    if not isinstance(unit, str):
        return None
    if variable in _VARIABLES[:2]:
        return Decimal(1) if unit in ("mph", "mp/h") else None
    if unit in _INCH_UNITS:
        return Decimal(1)
    if variable == "snowfall" and unit == "cm":
        return _CM_PER_INCH
    if variable in ("rain", "showers") and unit == "mm":
        return _MM_PER_INCH
    return None


def _reading(values: object, index: int, divisor: Decimal | None) -> Decimal | None:
    if divisor is None or not isinstance(values, list) or index >= len(values):
        return None
    value = values[index]
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        return None
    return Decimal(str(value)) / divisor


def _parse_day(payload: object, day: date, fetched_at: datetime) -> _ForecastDay | None:
    if not isinstance(payload, dict):
        return None
    hourly = payload.get("hourly")
    units = payload.get("hourly_units")
    if not isinstance(hourly, dict) or not isinstance(units, dict):
        return None
    times = hourly.get("time")
    if not isinstance(times, list):
        return None
    midnight = int(datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc).timestamp())
    valid_times = range(midnight, midnight + 86_400, 3600)
    columns = [(hourly.get(name), _unit_divisor(name, units.get(name))) for name in _VARIABLES]
    hours = {
        timestamp: _HourWeather(*(_reading(values, index, divisor) for values, divisor in columns))
        for index, timestamp in enumerate(times)
        if type(timestamp) is int and timestamp in valid_times
    }
    return _ForecastDay(hours, fetched_at) if hours else None


def _lookup(
    coordinate: Coordinate, instant: datetime, days: dict[DayKey, _ForecastDay]
) -> WeatherAtTime:
    lower, upper = _bracket(instant)
    earlier = days.get((coordinate, lower.date()))
    later = days.get((coordinate, upper.date()))
    first = earlier.hours.get(int(lower.timestamp()), _EMPTY_HOUR) if earlier else _EMPTY_HOUR
    last = later.hours.get(int(upper.timestamp()), _EMPTY_HOUR) if later else _EMPTY_HOUR

    wind = None
    if first.wind is not None and last.wind is not None:
        fraction = Decimal(str((instant - lower).total_seconds())) / 3600
        wind = float(first.wind + (last.wind - first.wind) * fraction)

    rain = None
    if last.rain is not None and last.showers is not None:
        rain = float(last.rain + last.showers)
    snow = float(last.snow) if last.snow is not None else None
    gust = float(last.gust) if last.gust is not None else None

    fetch_times = []
    if earlier and wind is not None:
        fetch_times.append(earlier.fetched_at)
    if later and any(value is not None for value in (wind, rain, snow, gust)):
        fetch_times.append(later.fetched_at)
    return WeatherAtTime(Forecast(wind, rain, snow), gust, min(fetch_times, default=None))


class OpenMeteoClient:
    def __init__(self, *, timeout: float = 8, opener=urlopen, clock=_now, sleep=_sleep) -> None:
        self._timeout = timeout
        self._sleep = sleep
        self._opener = opener
        self._clock = clock
        self._cache: OrderedDict[DayKey, _ForecastDay] = OrderedDict()
        self._lock = Lock()

    def _request(self, url: str):
        """GET a forecast URL, retrying transient failures; None when every attempt fails."""
        for delay in (0, *_RETRY_DELAYS):
            if delay:
                self._sleep(delay)
            try:
                with self._opener(url, timeout=self._timeout) as response:
                    return json.load(response)
            except HTTPError as error:
                error.close()
                _logger.warning("Open-Meteo HTTP %s (retry delay was %ss)", error.code, delay)
                if error.code not in _RETRYABLE_STATUS:
                    return None
            except ValueError:
                return None
            except (OSError, HTTPException) as error:
                _logger.warning("Open-Meteo %s (retry delay was %ss)", type(error).__name__, delay)
        return None

    def _fetch_batch(
        self, first_day: date, last_day: date, locations: list[Coordinate]
    ) -> dict[DayKey, _ForecastDay]:
        """Fetch every day in [first_day, last_day] for a batch in one request.

        Open-Meteo bills each location in a request as a call, so one multi-day
        request costs a third of three single-day requests.
        """
        params = {
            "latitude": ",".join(str(point.latitude) for point in locations),
            "longitude": ",".join(str(point.longitude) for point in locations),
            "hourly": ",".join(_VARIABLES),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "start_date": first_day.isoformat(),
            "end_date": last_day.isoformat(),
        }
        payload = self._request(f"{_API_URL}?{urlencode(params)}")
        if payload is None:
            return {}

        if len(locations) == 1 and isinstance(payload, dict):
            payload = [payload]
        if not isinstance(payload, list) or len(payload) != len(locations):
            return {}

        fetched_at = self._clock()
        forecasts = {}
        days = [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]
        for coordinate, data in zip(locations, payload):
            for day in days:
                forecast = _parse_day(data, day, fetched_at)
                if forecast is not None:
                    forecasts[(coordinate, day)] = forecast
        return forecasts

    def weather_at(self, requests: Iterable[ForecastRequest]) -> tuple[WeatherAtTime, ...]:
        """Return forecast readings in request order, including gaps from failed batches."""
        normalized = [(_rounded(point), instant) for point, instant in requests]
        keys = dict.fromkeys(
            (point, hour.date()) for point, instant in normalized for hour in _bracket(instant)
        )
        now = self._clock()
        latest_day = now.astimezone(timezone.utc).date() + timedelta(days=15)
        days = {}
        missing = defaultdict(list)
        with self._lock:
            for key in keys:
                coordinate, day = key
                cached = self._cache.get(key)
                if cached is not None and now - cached.fetched_at < _CACHE_TTL:
                    self._cache.move_to_end(key)
                    days[key] = cached
                elif day <= latest_day:
                    self._cache.pop(key, None)
                    missing[day].append(coordinate)

        if missing:
            first_day, last_day = min(missing), max(missing)
            locations = list(dict.fromkeys(point for points in missing.values() for point in points))
            with ThreadPoolExecutor(max_workers=_MAX_PARALLEL_BATCHES) as executor:
                batches = [
                    executor.submit(
                        self._fetch_batch, first_day, last_day, locations[start : start + _BATCH_SIZE]
                    )
                    for start in range(0, len(locations), _BATCH_SIZE)
                ]
                for batch in as_completed(batches):
                    forecasts = batch.result()
                    days.update(forecasts)
                    with self._lock:
                        for key, forecast in forecasts.items():
                            newer = self._cache.get(key)
                            if newer is None or forecast.fetched_at >= newer.fetched_at:
                                self._cache[key] = forecast
                                self._cache.move_to_end(key)
                        while len(self._cache) > _CACHE_SIZE:
                            self._cache.popitem(last=False)

        return tuple(_lookup(point, instant, days) for point, instant in normalized)
