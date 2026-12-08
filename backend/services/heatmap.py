"""Sample the trip corridor and score every forecast frame."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import pairwise
from math import asin, atan2, ceil, cos, degrees, floor, pi, radians, sin

from backend.domain.geometry import (
    EARTH_RADIUS_METERS,
    Coordinate,
    haversine_meters,
    interpolate_coordinate,
)
from backend.domain.risk import Checkpoint, score_checkpoint
from backend.providers.openmeteo import OpenMeteoClient


FRAME_COUNT = 49
STEP_SECONDS = 3600
_METERS_PER_MILE = 1609.344
_CORRIDOR_METERS = 25 * _METERS_PER_MILE
_INITIAL_SPACING_MILES = 15
_POINT_LIMIT = 200


@dataclass(frozen=True)
class Heatmap:
    starts_at: datetime
    spacing_miles: int
    points: tuple[Coordinate, ...]
    values: tuple[tuple[int | None, ...], ...]
    fetched_at: datetime | None


def _bearing(start: Coordinate, end: Coordinate) -> float:
    first, last = radians(start.latitude), radians(end.latitude)
    delta = radians(end.longitude - start.longitude)
    return atan2(sin(delta) * cos(last), cos(first) * sin(last) - sin(first) * cos(last) * cos(delta))


def _within_corridor(point: Coordinate, start: Coordinate, end: Coordinate, length: float, heading: float) -> bool:
    distance = haversine_meters(start, point)
    if distance <= _CORRIDOR_METERS:
        return True
    if distance > _CORRIDOR_METERS + length:
        return False
    angle = distance / EARTH_RADIUS_METERS
    difference = _bearing(start, point) - heading
    along = atan2(sin(angle) * cos(difference), cos(angle)) * EARTH_RADIUS_METERS
    if along <= 0:
        return False
    if along >= length:
        return haversine_meters(end, point) <= _CORRIDOR_METERS
    return abs(asin(sin(angle) * sin(difference))) * EARTH_RADIUS_METERS <= _CORRIDOR_METERS


def _segments(geometries):
    # Keep candidate searches small even when a provider polyline has sparse vertices.
    for geometry in geometries:
        for start, end in pairwise(geometry):
            count = max(1, ceil(haversine_meters(start, end) / _CORRIDOR_METERS))
            left = start
            for step in range(1, count + 1):
                right = end if step == count else interpolate_coordinate(start, end, step / count)
                yield left, right, haversine_meters(left, right), _bearing(left, right)
                left = right


def _nearby_cells(start: Coordinate, radius: float, spacing: float):
    angle = radius / EARTH_RADIUS_METERS
    reach = degrees(angle)
    lat_step = degrees(spacing / EARTH_RADIUS_METERS)
    first_row = ceil(max(-90, start.latitude - reach) / lat_step)
    last_row = floor(min(90, start.latitude + reach) / lat_step)
    lon_reach = (
        180 if abs(start.latitude) + reach >= 90
        else degrees(asin(sin(angle) / cos(radians(start.latitude))))
    )
    for row in range(first_row, last_row + 1):
        latitude = row * lat_step
        columns = max(1, ceil(2 * pi * EARTH_RADIUS_METERS * cos(radians(latitude)) / spacing))
        lon_step = 360 / columns
        first = ceil((start.longitude - lon_reach + 180) / lon_step)
        last = floor((start.longitude + lon_reach + 180) / lon_step)
        for col in range(first, min(last + 1, first + columns)):
            column = col % columns
            yield (row, column), Coordinate(latitude, column * lon_step - 180)


def corridor_grid(geometries: tuple[tuple[Coordinate, ...], ...]) -> tuple[tuple[Coordinate, ...], int]:
    segments = tuple(_segments(geometries))
    spacing_miles = _INITIAL_SPACING_MILES
    while True:
        points = {}
        for start, end, length, bearing in segments:
            for cell, point in _nearby_cells(start, _CORRIDOR_METERS + length, spacing_miles * _METERS_PER_MILE):
                if cell not in points and _within_corridor(point, start, end, length, bearing):
                    points[cell] = point
            if len(points) > _POINT_LIMIT:
                break
        if len(points) <= _POINT_LIMIT:
            if points:
                return tuple(points[cell] for cell in sorted(points)), spacing_miles
            return (geometries[0][0],), spacing_miles
        spacing_miles = ceil(spacing_miles * 1.25)


def build_heatmap(
    geometries: tuple[tuple[Coordinate, ...], ...],
    departure: datetime,
    cargo_lbs: float,
    weather_client: OpenMeteoClient,
) -> Heatmap:
    points, spacing = corridor_grid(geometries)
    start = departure.astimezone(timezone.utc)
    times = [start + timedelta(seconds=hour * STEP_SECONDS) for hour in range(FRAME_COUNT)]
    readings = iter(weather_client.weather_at((point, instant) for point in points for instant in times))
    values = []
    oldest = None
    for _ in points:
        row = []
        for _ in times:
            reading = next(readings)
            score = score_checkpoint(Checkpoint(0, reading.forecast), cargo_lbs).level
            row.append(None if score is None else score.value)
            if score is not None and reading.fetched_at is not None:
                oldest = min(oldest, reading.fetched_at) if oldest is not None else reading.fetched_at
        values.append(tuple(row))
    return Heatmap(start, spacing, points, tuple(values), oldest)
