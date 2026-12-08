"""Coordinate and polyline operations for routing and checkpoint sampling."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import product
from math import asin, cos, dist, floor, radians, sin, sqrt
from typing import Iterator


EARTH_RADIUS_METERS = 6_371_008.8
_SAMPLE_SPACING_METERS = 50
_MATCH_DISTANCE_METERS = 30
_CELL_METERS = 100
Vector = tuple[float, float, float]


@dataclass(frozen=True)
class Coordinate:
    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        if not -90 <= self.latitude <= 90 or not -180 <= self.longitude <= 180:
            raise ValueError("Invalid geographic coordinates")

    def geojson_position(self) -> tuple[float, float]:
        return self.longitude, self.latitude


def haversine_meters(start: Coordinate, end: Coordinate) -> float:
    start_lat, end_lat = radians(start.latitude), radians(end.latitude)
    delta_lon = radians(end.longitude - start.longitude)
    value = sin((end_lat - start_lat) / 2) ** 2
    value += cos(start_lat) * cos(end_lat) * sin(delta_lon / 2) ** 2
    return 2 * EARTH_RADIUS_METERS * asin(sqrt(min(1, value)))


def interpolate_coordinate(start: Coordinate, end: Coordinate, fraction: float) -> Coordinate:
    latitude = start.latitude + (end.latitude - start.latitude) * fraction
    delta_lon = end.longitude - start.longitude
    if abs(delta_lon) > 180:
        delta_lon -= 360 if delta_lon > 0 else -360
    longitude = start.longitude + delta_lon * fraction
    if not -180 <= longitude <= 180:
        longitude = (longitude + 180) % 360 - 180
    return Coordinate(latitude, longitude)


def _earth_vector(point: Coordinate) -> Vector:
    lat, lon = radians(point.latitude), radians(point.longitude)
    radius = EARTH_RADIUS_METERS * cos(lat)
    return radius * cos(lon), radius * sin(lon), EARTH_RADIUS_METERS * sin(lat)


def _sample_line(line: tuple[Coordinate, ...]) -> Iterator[Vector]:
    """Yield original vertices and points at 50-meter intervals along the line."""
    start_vector = _earth_vector(line[0])
    yield start_vector
    offset = 0.0
    next_sample = _SAMPLE_SPACING_METERS
    for start, end in zip(line, line[1:]):
        end_vector = _earth_vector(end)
        length = haversine_meters(start, end)
        next_offset = offset + length
        while next_sample < next_offset:
            fraction = (next_sample - offset) / length
            angle = length / EARTH_RADIUS_METERS
            if angle < 1e-6:
                a, b = 1 - fraction, fraction
            else:
                a = sin((1 - fraction) * angle) / sin(angle)
                b = sin(fraction * angle) / sin(angle)
            yield tuple(a * left + b * right for left, right in zip(start_vector, end_vector))
            next_sample += _SAMPLE_SPACING_METERS
        if next_sample == next_offset:
            next_sample += _SAMPLE_SPACING_METERS
        yield end_vector
        offset, start_vector = next_offset, end_vector


def _cell(point: Vector) -> tuple[int, int, int]:
    x, y, z = point
    return floor(x / _CELL_METERS), floor(y / _CELL_METERS), floor(z / _CELL_METERS)


def _distance_to_segment(point: Vector, start: Vector, end: Vector) -> float:
    direction = tuple(right - left for left, right in zip(start, end))
    squared_length = sum(component**2 for component in direction)
    if squared_length == 0:
        return dist(point, start)
    projection = sum((axis - left) * delta for axis, left, delta in zip(point, start, direction))
    fraction = min(1, max(0, projection / squared_length))
    nearest = tuple(left + fraction * delta for left, delta in zip(start, direction))
    return dist(point, nearest)


def _follows_line(samples: tuple[Vector, ...], line: tuple[Vector, ...]) -> bool:
    # Segments are at most 50 m long. A segment within 30 m of a sample
    # therefore has its start in the sample's 100 m cell or a neighboring cell.
    segments_by_cell = defaultdict(list)
    for start, end in zip(line, line[1:]):
        segments_by_cell[_cell(start)].append((start, end))

    for point in samples:
        x, y, z = _cell(point)
        neighbors = product(range(x - 1, x + 2), range(y - 1, y + 2), range(z - 1, z + 2))
        if not any(
            _distance_to_segment(point, start, end) <= _MATCH_DISTANCE_METERS
            for cell in neighbors
            for start, end in segments_by_cell.get(cell, ())
        ):
            return False
    return True


def same_route_geometry(
    first: tuple[Coordinate, ...],
    second: tuple[Coordinate, ...],
    first_length: float,
    second_length: float,
) -> bool:
    if first == second:
        return True
    if abs(first_length - second_length) > 0.01 * max(first_length, second_length):
        return False
    first_samples, second_samples = tuple(_sample_line(first)), tuple(_sample_line(second))
    return _follows_line(first_samples, second_samples) and _follows_line(second_samples, first_samples)
