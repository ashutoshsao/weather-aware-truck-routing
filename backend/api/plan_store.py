import re
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from django.core.cache import cache

from backend.domain.geometry import Coordinate


PLAN_TTL_SECONDS = 3600


@dataclass(frozen=True)
class HeatmapPlan:
    departure_at: datetime
    cargo_lbs: float
    geometries: tuple[tuple[Coordinate, ...], ...]


def save_heatmap_plan(plan: HeatmapPlan) -> str:
    plan_id = uuid4().hex
    cache.set(f"heatmap-plan:{plan_id}", plan, timeout=PLAN_TTL_SECONDS)
    return plan_id


def get_heatmap_plan(plan_id: str) -> HeatmapPlan | None:
    if re.fullmatch(r"[0-9a-f]{32}", plan_id) is None:
        return None
    return cache.get(f"heatmap-plan:{plan_id}")
