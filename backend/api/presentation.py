from datetime import timezone

from backend.domain.risk import segment_risk_level


def utc_string(instant):
    return instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if instant else None


def _risk_level(level):
    return level.name.lower() if level is not None else None


def place_data(place):
    return {
        "label": place.label,
        "position": place.coordinate.geojson_position(),
        "timeZone": place.time_zone,
    }


def _checkpoint_data(item, risk, geometry_index):
    point, weather = item.checkpoint, item.weather
    return {
        "position": point.coordinate.geojson_position(),
        "geometryIndex": geometry_index,
        "distanceMiles": point.distance_miles,
        "elapsedDrivingSeconds": point.driving_seconds,
        "eta": utc_string(point.eta),
        "weather": {
            "windMph": weather.forecast.wind_mph,
            "gustMph": weather.gust_mph,
            "rainInPerHour": weather.forecast.rain_in_per_hour,
            "snowInPerHour": weather.forecast.snow_in_per_hour,
            "fetchedAt": utc_string(weather.fetched_at),
        },
        "riskLevel": _risk_level(risk.level),
        "riskFactors": risk.factors,
    }


def _route_data(weather_route, risk):
    route = weather_route.route
    risk_miles = {_risk_level(level): float(miles) for level, miles in risk.miles_by_level.items()}
    coordinates = []
    checkpoints = []
    next_vertex = 0
    for item, assessed in zip(weather_route.checkpoints, risk.checkpoints):
        point = item.checkpoint
        stop = point.vertex_index if point.between_vertices else point.vertex_index + 1
        coordinates.extend(vertex.geojson_position() for vertex in route.geometry[next_vertex:stop])
        next_vertex = stop
        if point.between_vertices:
            coordinates.append(point.coordinate.geojson_position())
        checkpoints.append(_checkpoint_data(item, assessed, len(coordinates) - 1))
    return {
        "id": route.id,
        "geometry": {
            "type": "LineString",
            "coordinates": coordinates,
        },
        "distanceMiles": weather_route.checkpoints[-1].checkpoint.distance_miles,
        "durationSeconds": route.driving_seconds,
        "checkpoints": checkpoints,
        "segmentRiskLevels": [
            _risk_level(segment_risk_level(start.level, end.level))
            for start, end in zip(risk.checkpoints, risk.checkpoints[1:])
        ],
        "riskMiles": {**risk_miles, "unknown": float(risk.unknown_miles)},
        "forecastCoverage": float(risk.coverage),
        "forecastFetchedAt": utc_string(weather_route.fetched_at),
        "averageRisk": float(risk.average_risk) if risk.average_risk is not None else None,
    }


def plan_data(plan_id, inputs, route_options, weather_plan):
    rec = weather_plan.recommendation
    risk_by_id = {risk.route.id: risk for risk in (*rec.ranked_routes, *rec.partial_routes)}
    departure = inputs["departureAt"]
    return {
        "planId": plan_id,
        "departureAt": utc_string(departure),
        "departureUtcOffsetMinutes": int(departure.utcoffset().total_seconds() / 60),
        "origin": place_data(inputs["origin"]),
        "destination": place_data(inputs["destination"]),
        "cargoLbs": inputs["cargoLbs"],
        "intervalMiles": inputs["intervalMiles"],
        "routes": [_route_data(item, risk_by_id[item.route.id]) for item in weather_plan.routes],
        "routeNotice": route_options.notice,
        "recommendation": {
            "routeId": rec.recommended_route.route.id if rec.recommended_route else None,
            "rankedRouteIds": [risk.route.id for risk in rec.ranked_routes],
            "partialRouteIds": [risk.route.id for risk in rec.partial_routes],
            "explanation": rec.explanation,
            "warning": rec.warning,
        },
    }
