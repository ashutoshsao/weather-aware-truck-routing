import logging
from time import perf_counter

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from backend.api.errors import error_response, routing_error_response
from backend.api.plan_store import HeatmapPlan, get_heatmap_plan, save_heatmap_plan
from backend.api.presentation import place_data, plan_data, utc_string
from backend.api.serializers import GeocodeInput, PlanInput
from backend.providers.openmeteo import OpenMeteoClient
from backend.providers.tomtom import TomTomClient, TomTomError
from backend.services.checkpoints import assess_route_weather
from backend.services.heatmap import FRAME_COUNT, STEP_SECONDS, build_heatmap


logger = logging.getLogger(__name__)
_weather_client = OpenMeteoClient()


def _routing_client():
    key = settings.TOMTOM_API_KEY.strip()
    if not key:
        raise TomTomError("unavailable")
    return TomTomClient(key)


@api_view(["GET"])
def geocode(request):
    serializer = GeocodeInput(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    try:
        places = _routing_client().search(serializer.validated_data["q"])
    except TomTomError as error:
        return routing_error_response(error)
    return Response({"suggestions": [place_data(place) for place in places]})


@api_view(["POST"])
def plan(request):
    serializer = PlanInput(data=request.data, context={"now": timezone.now()})
    serializer.is_valid(raise_exception=True)
    inputs = serializer.validated_data
    departure, cargo = inputs["departureAt"], inputs["cargoLbs"]
    started = perf_counter()
    try:
        options = _routing_client().plan_routes(
            inputs["origin"].coordinate, inputs["destination"].coordinate, departure, cargo
        )
    except TomTomError as error:
        return routing_error_response(error)

    routed = perf_counter()
    forecast = assess_route_weather(options.routes, departure, cargo, _weather_client, inputs["intervalMiles"])
    weathered = perf_counter()
    plan_id = save_heatmap_plan(HeatmapPlan(departure, cargo, tuple(route.geometry for route in options.routes)))
    timing = f"routing;dur={(routed - started) * 1000:.0f}, weather;dur={(weathered - routed) * 1000:.0f}"
    logger.info("plan %s timing: %s", plan_id, timing)
    return Response(plan_data(plan_id, inputs, options, forecast), status=201, headers={"Server-Timing": timing})


@api_view(["GET"])
def heatmap(request, plan_id):
    saved_plan = get_heatmap_plan(plan_id)
    if saved_plan is None:
        return error_response(404, "plan_not_found", "This trip plan has expired or is unavailable.")

    result_key = f"heatmap-result:{plan_id}"
    cached = cache.get(result_key)
    if cached is not None:
        return Response(cached, headers={"Cache-Control": "no-store"})

    started = perf_counter()
    result = build_heatmap(saved_plan.geometries, saved_plan.departure_at, saved_plan.cargo_lbs, _weather_client)
    timing = f"heatmap;dur={(perf_counter() - started) * 1000:.0f}"
    logger.info("heatmap %s timing: %s", plan_id, timing)
    payload = {
        "planId": plan_id,
        "startsAt": utc_string(result.starts_at),
        "stepSeconds": STEP_SECONDS,
        "frameCount": FRAME_COUNT,
        "gridSpacingMiles": result.spacing_miles,
        "points": [point.geojson_position() for point in result.points],
        "values": result.values,
        "forecastFetchedAt": utc_string(result.fetched_at),
    }
    if result.fetched_at is not None and all(None not in row for row in result.values):
        age = max(0, (timezone.now() - result.fetched_at).total_seconds())
        ttl = int(900 - age)
        if ttl > 0:
            cache.set(result_key, payload, timeout=ttl)
    return Response(payload, headers={"Cache-Control": "no-store", "Server-Timing": timing})
