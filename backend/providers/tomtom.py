"""Search and truck routing using the TomTom HTTP APIs."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from http.client import HTTPException
from math import isfinite
from socket import timeout as SocketTimeout
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from backend.domain.geometry import Coordinate, haversine_meters, same_route_geometry


_API_URL = "https://api.tomtom.com"
_ROUTE_LIMIT = 3
_MESSAGES = {
    "no_route": "No truck route was found between these locations.",
    "unmatched_location": "A location could not be matched to a drivable road.",
    "timeout": "TomTom did not respond in time.",
    "rate_limited": "TomTom is rate limiting requests. Try again shortly.",
    "unavailable": "TomTom is temporarily unavailable.",
    "invalid_response": "TomTom did not return usable data.",
    "request_failed": "TomTom could not process the request.",
}


class TomTomError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(_MESSAGES[code])


@dataclass(frozen=True)
class Place:
    label: str
    coordinate: Coordinate
    time_zone: str | None


@dataclass(frozen=True)
class RouteVertex:
    coordinate: Coordinate
    distance_meters: float
    driving_seconds: float


@dataclass(frozen=True)
class TruckRoute:
    id: str
    geometry: tuple[Coordinate, ...]
    distance_meters: float
    driving_seconds: float
    vertices: tuple[RouteVertex, ...]


@dataclass(frozen=True)
class RouteOptions:
    routes: tuple[TruckRoute, ...]
    notice: str | None = None


def _coordinate(point: dict) -> Coordinate:
    lat, lon = point["latitude"], point["longitude"]
    if type(lat) not in (int, float) or type(lon) not in (int, float):
        raise ValueError("Invalid geographic coordinates")
    return Coordinate(lat, lon)


def _nonnegative_number(value: object) -> float:
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        raise ValueError("Invalid route progress value")
    return value


def _gross_weight_kg(cargo_lbs: float) -> int:
    cargo = Decimal(str(cargo_lbs))
    if not cargo.is_finite() or cargo < 0:
        raise ValueError("Cargo weight must be finite and nonnegative")
    gross_kg = (cargo + 35_000) * Decimal("0.45359237")
    return int(gross_kg.to_integral_value(rounding=ROUND_CEILING))


def _parse_route(route: dict) -> TruckRoute:
    legs = route["legs"]
    if len(legs) != 1:
        raise ValueError("Expected a single route leg")
    geometry = tuple(_coordinate(point) for point in legs[0]["points"])
    if len(geometry) < 2:
        raise ValueError("Route geometry needs at least two coordinates")

    summary = route["summary"]
    distance = _nonnegative_number(summary["lengthInMeters"])
    duration = _nonnegative_number(summary["travelTimeInSeconds"])
    if not distance or not duration:
        raise ValueError("Route summary needs positive distance and driving time")

    anchors = []
    for point in route["progress"]:
        index = point["pointIndex"]
        if type(index) is not int or not 0 <= index < len(geometry):
            raise ValueError("Progress point is outside the route geometry")
        meters = _nonnegative_number(point["distanceInMeters"])
        seconds = _nonnegative_number(point["travelTimeInSeconds"])
        anchors.append((index, meters, seconds))

    if not anchors or anchors[0] != (0, 0, 0):
        raise ValueError("Route progress is missing its origin anchor")
    if anchors[-1] != (len(geometry) - 1, distance, duration):
        raise ValueError("Route progress endpoint must agree with the summary")

    vertices = [RouteVertex(geometry[0], 0, 0)]
    for (start, start_m, start_s), (end, end_m, end_s) in zip(anchors, anchors[1:]):
        if end <= start or end_m < start_m or end_s < start_s:
            raise ValueError("Route progress must be ordered")
        offsets = [0.0]
        for left, right in zip(geometry[start:end], geometry[start + 1 : end + 1]):
            offsets.append(offsets[-1] + haversine_meters(left, right))
        if offsets[-1] == 0 and end_m != start_m:
            raise ValueError("Route progress assigns distance to stationary geometry")
        for index in range(start + 1, end):
            fraction = offsets[index - start] / offsets[-1] if offsets[-1] else 0
            vertices.append(
                RouteVertex(
                    geometry[index],
                    start_m + fraction * (end_m - start_m),
                    start_s + fraction * (end_s - start_s),
                )
            )
        vertices.append(RouteVertex(geometry[end], end_m, end_s))
    return TruckRoute("", geometry, distance, duration, tuple(vertices))


def _parse_place(result: dict) -> Place:
    position = result["position"]
    coordinate = _coordinate({"latitude": position["lat"], "longitude": position["lon"]})
    address = result["address"]["freeformAddress"].strip()
    if not address:
        raise ValueError("Search suggestion is missing an address label")
    name = (result.get("poi") or {}).get("name")
    zone = (result.get("timeZone") or {}).get("ianaId")
    label = f"{name}, {address}" if name and name.casefold() != address.casefold() else address
    return Place(label, coordinate, zone if isinstance(zone, str) and zone else None)


def _http_error_code(error: HTTPError) -> str:
    if error.code == 429:
        return "rate_limited"
    if error.code in (408, 504):
        return "timeout"
    if error.code >= 500:
        return "unavailable"
    try:
        detail = json.load(error).get("detailedError", {})
        provider_code = detail.get("code")
    except (ValueError, OSError, AttributeError, HTTPException):
        provider_code = None
    if not isinstance(provider_code, str):
        return "request_failed"
    return {
        "NO_ROUTE_FOUND": "no_route",
        "MAP_MATCHING_FAILURE": "unmatched_location",
        "COMPUTE_TIME_LIMIT_EXCEEDED": "timeout",
    }.get(provider_code, "request_failed")


class TomTomClient:
    def __init__(self, api_key: str, *, timeout: float = 8, opener=urlopen) -> None:
        if not api_key.strip():
            raise ValueError("TomTom API key is required")
        self._api_key = api_key
        self._timeout = timeout
        self._opener = opener

    def _get(self, path: str, params: list[tuple[str, str]]) -> dict:
        query = urlencode([*params, ("key", self._api_key)])
        try:
            with self._opener(f"{_API_URL}{path}?{query}", timeout=self._timeout) as response:
                payload = json.load(response)
        except HTTPError as error:
            with error:
                raise TomTomError(_http_error_code(error)) from None
        except URLError as error:
            code = "timeout" if isinstance(error.reason, (TimeoutError, SocketTimeout)) else "unavailable"
            raise TomTomError(code) from None
        except (TimeoutError, SocketTimeout):
            raise TomTomError("timeout") from None
        except (OSError, HTTPException):
            raise TomTomError("unavailable") from None
        except ValueError:
            raise TomTomError("invalid_response") from None
        if not isinstance(payload, dict):
            raise TomTomError("invalid_response")
        return payload

    def search(self, query: str) -> tuple[Place, ...]:
        query = query.strip()
        if not query:
            return ()
        payload = self._get(
            f"/search/2/search/{quote(query, safe='')}.json",
            [("typeahead", "true"), ("countrySet", "US"), ("limit", "5"), ("timeZone", "iana")],
        )
        results = payload.get("results")
        if not isinstance(results, list):
            raise TomTomError("invalid_response")
        places = []
        for result in results:
            try:
                places.append(_parse_place(result))
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
        if results and not places:
            raise TomTomError("invalid_response")
        return tuple(places[:5])

    def _route_candidates(self, path: str, params: list[tuple[str, str]]) -> list[TruckRoute]:
        routes = self._get(path, params).get("routes")
        if not isinstance(routes, list):
            raise TomTomError("invalid_response")
        candidates = []
        for route in routes:
            try:
                candidates.append(_parse_route(route))
            except (IndexError, KeyError, OverflowError, TypeError, ValueError):
                continue
        if routes and not candidates:
            raise TomTomError("invalid_response")
        return candidates

    def plan_routes(
        self, origin: Coordinate, destination: Coordinate, departure: datetime, cargo_lbs: float
    ) -> RouteOptions:
        if departure.utcoffset() is None:
            raise ValueError("Departure must include a time zone or UTC offset")
        endpoints = f"{origin.latitude},{origin.longitude}:{destination.latitude},{destination.longitude}"
        path = f"/routing/1/calculateRoute/{endpoints}/json"
        common = [
            ("travelMode", "truck"),
            ("vehicleCommercial", "true"),
            ("traffic", "true"),
            ("departAt", departure.isoformat()),
            ("vehicleWeight", str(_gross_weight_kg(cargo_lbs))),
            ("routeRepresentation", "polyline"),
            ("extendedRouteRepresentation", "distance"),
            ("extendedRouteRepresentation", "travelTime"),
        ]
        routes = []
        for profile, alternatives in (("fastest", "2"), ("short", "0"), ("eco", "0")):
            params = [*common, ("routeType", profile), ("maxAlternatives", alternatives)]
            if profile == "fastest":
                params.append(("alternativeType", "anyRoute"))
            try:
                candidates = self._route_candidates(path, params)
            except TomTomError:
                if profile == "fastest":
                    raise
                continue
            if profile == "fastest" and not candidates:
                raise TomTomError("no_route")

            for candidate in candidates:
                if any(
                    same_route_geometry(
                        candidate.geometry, route.geometry, candidate.distance_meters, route.distance_meters
                    )
                    for route in routes
                ):
                    continue
                routes.append(replace(candidate, id=f"route-{len(routes) + 1}"))
                if len(routes) == _ROUTE_LIMIT:
                    return RouteOptions(tuple(routes))

        count = len(routes)
        noun = "route" if count == 1 else "routes"
        return RouteOptions(tuple(routes), f"{count} distinct truck {noun} found.")
