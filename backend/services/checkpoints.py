"""Sample truck routes, match weather at arrival, and score the alternatives."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Sequence

from backend.domain.geometry import Coordinate, interpolate_coordinate
from backend.domain.risk import Checkpoint, Recommendation, Route, recommend_route
from backend.providers.openmeteo import OpenMeteoClient, WeatherAtTime
from backend.providers.tomtom import TruckRoute


_METERS_PER_MILE = Decimal("1609.344")


@dataclass(frozen=True)
class RouteCheckpoint:
    coordinate: Coordinate
    distance_miles: float
    driving_seconds: float
    eta: datetime
    vertex_index: int
    between_vertices: bool = False


@dataclass(frozen=True)
class CheckpointWeather:
    checkpoint: RouteCheckpoint
    weather: WeatherAtTime


@dataclass(frozen=True)
class RouteWeather:
    route: TruckRoute
    checkpoints: tuple[CheckpointWeather, ...]
    fetched_at: datetime | None


@dataclass(frozen=True)
class WeatherPlan:
    routes: tuple[RouteWeather, ...]
    recommendation: Recommendation


def sample_checkpoints(
    route: TruckRoute, departure: datetime, interval_miles: int = 25
) -> tuple[RouteCheckpoint, ...]:
    if interval_miles not in (10, 25, 50):
        raise ValueError("Checkpoint spacing must be 10, 25, or 50 miles")
    if departure.utcoffset() is None:
        raise ValueError("Departure must include a time zone or UTC offset")

    start = departure.astimezone(timezone.utc)
    route_meters = Decimal(str(route.distance_meters))
    step = _METERS_PER_MILE * interval_miles
    offsets = tuple(vertex.distance_meters for vertex in route.vertices)

    first = route.vertices[0]
    checkpoints = [RouteCheckpoint(first.coordinate, 0, first.driving_seconds, start, 0)]
    target = step
    while target < route_meters:
        meters = float(target)
        index = bisect_left(offsets, meters)
        right = route.vertices[index]
        between_vertices = right.distance_meters != meters
        if not between_vertices:
            coordinate, seconds = right.coordinate, right.driving_seconds
        else:
            left = route.vertices[index - 1]
            fraction = (meters - left.distance_meters) / (right.distance_meters - left.distance_meters)
            coordinate = interpolate_coordinate(left.coordinate, right.coordinate, fraction)
            seconds = left.driving_seconds + fraction * (right.driving_seconds - left.driving_seconds)
        checkpoints.append(RouteCheckpoint(
            coordinate, float(target / _METERS_PER_MILE), seconds, start + timedelta(seconds=seconds),
            index, between_vertices,
        ))
        target += step

    last = route.vertices[-1]
    checkpoints.append(RouteCheckpoint(
        last.coordinate,
        float(route_meters / _METERS_PER_MILE),
        last.driving_seconds,
        start + timedelta(seconds=last.driving_seconds),
        len(route.vertices) - 1,
    ))
    return tuple(checkpoints)


def assess_route_weather(
    routes: Sequence[TruckRoute],
    departure: datetime,
    cargo_lbs: float,
    weather_client: OpenMeteoClient,
    interval_miles: int = 25,
) -> WeatherPlan:
    sampled = [sample_checkpoints(route, departure, interval_miles) for route in routes]
    readings = iter(weather_client.weather_at(
        (point.coordinate, point.eta) for checkpoints in sampled for point in checkpoints
    ))
    weather_routes = []
    risk_routes = []
    for route, checkpoints in zip(routes, sampled):
        matched = tuple(CheckpointWeather(point, next(readings)) for point in checkpoints)
        fetched_at = min(
            (item.weather.fetched_at for item in matched if item.weather.fetched_at is not None),
            default=None,
        )
        weather_routes.append(RouteWeather(route, matched, fetched_at))
        risk_routes.append(Route(
            route.id,
            route.driving_seconds,
            tuple(Checkpoint(item.checkpoint.distance_miles, item.weather.forecast) for item in matched),
        ))
    return WeatherPlan(tuple(weather_routes), recommend_route(risk_routes, cargo_lbs))
