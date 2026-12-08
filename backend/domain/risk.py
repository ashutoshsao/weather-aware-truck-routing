"""Classify forecast conditions and rank routes by their forecast exposure."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum
from typing import Sequence


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


@dataclass(frozen=True)
class Forecast:
    wind_mph: float | None = None
    rain_in_per_hour: float | None = None
    snow_in_per_hour: float | None = None


@dataclass(frozen=True)
class Checkpoint:
    distance_miles: float
    forecast: Forecast


@dataclass(frozen=True)
class CheckpointRisk:
    checkpoint: Checkpoint
    level: RiskLevel | None
    factors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Route:
    id: str
    duration_seconds: float
    checkpoints: tuple[Checkpoint, ...]


@dataclass(frozen=True)
class RouteRisk:
    route: Route
    checkpoints: tuple[CheckpointRisk, ...]
    miles_by_level: dict[RiskLevel, Decimal]
    unknown_miles: Decimal
    coverage: Decimal
    average_risk: Decimal | None


@dataclass(frozen=True)
class Recommendation:
    ranked_routes: tuple[RouteRisk, ...]
    partial_routes: tuple[RouteRisk, ...]
    recommended_route: RouteRisk | None
    explanation: str
    warning: str | None = None


def _nonnegative_decimal(value: float, name: str) -> Decimal:
    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return number


def _wind_risk(wind: Decimal, cargo: Decimal) -> RiskLevel:
    if wind >= 55:
        return RiskLevel.NO_TRAVEL
    if wind >= 45:
        return RiskLevel.NO_TRAVEL if cargo > 30_000 else RiskLevel.SEVERE
    if wind >= 35:
        return RiskLevel.SEVERE if cargo > 40_000 else RiskLevel.HIGH
    if wind >= 25:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def _precipitation_risk(
    rate: Decimal, moderate: Decimal, high: Decimal, severe: Decimal, maximum: Decimal
) -> RiskLevel:
    if rate > maximum:
        return RiskLevel.NO_TRAVEL
    if rate >= severe:
        return RiskLevel.SEVERE
    if rate >= high:
        return RiskLevel.HIGH
    if rate >= moderate:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


_RAIN_THRESHOLDS = tuple(map(Decimal, ("0.10", "0.25", "0.50", "1.00")))
_SNOW_THRESHOLDS = tuple(map(Decimal, ("0.50", "1.00", "2.00", "3.00")))


def score_checkpoint(checkpoint: Checkpoint, cargo_lbs: float) -> CheckpointRisk:
    cargo = _nonnegative_decimal(cargo_lbs, "Cargo weight")
    weather = checkpoint.forecast
    wind, rain, snow = weather.wind_mph, weather.rain_in_per_hour, weather.snow_in_per_hour
    if wind is None or rain is None or snow is None:
        return CheckpointRisk(checkpoint, None)

    levels = {
        "wind": _wind_risk(_nonnegative_decimal(wind, "Wind speed"), cargo),
        "rain": _precipitation_risk(_nonnegative_decimal(rain, "Rain rate"), *_RAIN_THRESHOLDS),
        "snow": _precipitation_risk(_nonnegative_decimal(snow, "Snow rate"), *_SNOW_THRESHOLDS),
    }
    worst = max(levels.values())
    factors = tuple(name for name, level in levels.items() if level == worst)
    return CheckpointRisk(checkpoint, worst, factors)


def segment_risk_level(start: RiskLevel | None, end: RiskLevel | None) -> RiskLevel | None:
    return None if start is None or end is None else max(start, end)


def assess_route(route: Route, cargo_lbs: float) -> RouteRisk:
    _nonnegative_decimal(route.duration_seconds, "Trip duration")
    distances = tuple(
        _nonnegative_decimal(checkpoint.distance_miles, "Checkpoint distance")
        for checkpoint in route.checkpoints
    )
    if len(distances) < 2 or distances[0] != 0 or distances[-1] == 0:
        raise ValueError("Route needs an origin at mile zero and a destination beyond it")

    checkpoints = tuple(score_checkpoint(point, cargo_lbs) for point in route.checkpoints)
    miles_by_level = dict.fromkeys(RiskLevel, Decimal(0))
    unknown_miles = Decimal(0)
    for index, (start, end) in enumerate(zip(distances, distances[1:])):
        length = end - start
        if length < 0:
            raise ValueError("Checkpoint distances must be in route order")
        level = segment_risk_level(checkpoints[index].level, checkpoints[index + 1].level)
        if level is None:
            unknown_miles += length
        else:
            miles_by_level[level] += length

    scored_miles = distances[-1] - unknown_miles
    weighted_risk = sum(miles * level.value for level, miles in miles_by_level.items())
    return RouteRisk(
        route=route,
        checkpoints=checkpoints,
        miles_by_level=miles_by_level,
        unknown_miles=unknown_miles,
        coverage=scored_miles / distances[-1],
        average_risk=weighted_risk / scored_miles if scored_miles else None,
    )


def _ranking_values(route: RouteRisk) -> tuple[Decimal, ...]:
    assert route.average_risk is not None
    return (
        route.miles_by_level[RiskLevel.NO_TRAVEL],
        route.miles_by_level[RiskLevel.SEVERE],
        route.miles_by_level[RiskLevel.HIGH],
        route.average_risk,
        Decimal(str(route.route.duration_seconds)),
    )


def _format_miles(miles: Decimal) -> str:
    if miles >= 1:
        rounded = round(miles)
        return f"{rounded:,} mile{'s' if rounded != 1 else ''}"
    return f"{_distinct_digits(miles, Decimal(0))[0]} miles"


def _distinct_digits(first: Decimal, second: Decimal, minimum: int = 1) -> tuple[str, str]:
    """Format two numbers with just enough decimals that unequal values read differently."""
    for places in range(minimum, 7):
        a, b = f"{first:.{places}f}", f"{second:.{places}f}"
        if a != b:
            return a, b
    return a, b


def _format_duration(seconds: Decimal) -> str:
    if seconds < 60:
        return "under 1 min"
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    return f"{hours} h" if hours else f"{minutes} min"


_MILE_CRITERIA = ("No Travel", "Severe", "High")


def _explain_ranking(ranked: tuple[RouteRisk, ...]) -> str:
    if len(ranked) == 1:
        return "This is the only route with complete forecast coverage."

    first, second = ranked[:2]
    values = zip(_ranking_values(first), _ranking_values(second))
    for index, (first_value, second_value) in enumerate(values):
        if first_value == second_value:
            continue
        difference = second_value - first_value
        if index < len(_MILE_CRITERIA):
            return (
                f"{_format_miles(difference)} less {_MILE_CRITERIA[index]} driving "
                "than the next-best route."
            )
        if index == len(_MILE_CRITERIA):
            return (
                f"Lower average risk than the next-best route "
                f"({' vs '.join(_distinct_digits(first_value, second_value, 2))} on a 0–4 scale), "
                "with the same No Travel, Severe, and High miles."
            )
        return (
            f"{_format_duration(difference)} faster than the next-best route, "
            "with the same weather risk."
        )
    return "Tied on all comparison criteria. Shown first in provider order."


def recommend_route(routes: Sequence[Route], cargo_lbs: float) -> Recommendation:
    _nonnegative_decimal(cargo_lbs, "Cargo weight")
    assessments = tuple(assess_route(route, cargo_lbs) for route in routes)
    complete = (route for route in assessments if route.unknown_miles == 0)
    ranked = tuple(sorted(complete, key=_ranking_values))
    partial = tuple(route for route in assessments if route.unknown_miles > 0)
    if not ranked:
        explanation = (
            "Forecast coverage was insufficient to recommend a route."
            if partial
            else "No routes were available to recommend."
        )
        return Recommendation(ranked, partial, None, explanation)

    first = ranked[0]
    explanation = _explain_ranking(ranked)
    if first.miles_by_level[RiskLevel.NO_TRAVEL] > 0:
        warning = "Every route with complete forecast coverage has No Travel miles."
        return Recommendation(ranked, partial, None, explanation, warning)
    return Recommendation(ranked, partial, first, explanation)
