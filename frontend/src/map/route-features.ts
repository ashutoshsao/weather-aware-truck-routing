import type { FeatureCollection, LineString, Point } from "geojson";

import type { PlanResponse, Position } from "../api/types";
import { duration, miles } from "../planner/format";

export function unwrapRoute(coordinates: Position[], reference: number): Position[] {
  return coordinates.map(([longitude, latitude]) => {
    const aligned = longitude + 360 * Math.round((reference - longitude) / 360);
    reference = aligned;
    return [aligned, latitude];
  });
}

export function routeFeatures(plan: PlanResponse | null) {
  const routes: FeatureCollection<LineString> = { type: "FeatureCollection", features: [] };
  const segments: FeatureCollection<LineString> = { type: "FeatureCollection", features: [] };
  const checkpoints: FeatureCollection<Point> = { type: "FeatureCollection", features: [] };
  const locations = new globalThis.Map<string, Position[]>();

  if (plan) plan.routes.forEach((route, routeIndex) => {
    const coordinates = unwrapRoute(route.geometry.coordinates, plan.origin.position[0]);
    locations.set(route.id, coordinates);
    routes.features.push({
      type: "Feature", geometry: { type: "LineString", coordinates },
      properties: {
        routeId: route.id,
        label: `${routeIndex + 1} · ${miles(route.distanceMiles)} · ${duration(route.durationSeconds)}`,
        recommended: plan.recommendation.routeId === route.id,
      },
    });
    route.checkpoints.forEach((checkpoint, checkpointIndex) => {
      checkpoints.features.push({
        type: "Feature", geometry: { type: "Point", coordinates: coordinates[checkpoint.geometryIndex] },
        properties: { routeId: route.id, checkpointIndex, risk: checkpoint.riskLevel ?? "unknown" },
      });
      const next = route.checkpoints[checkpointIndex + 1];
      if (next) segments.features.push({
        type: "Feature",
        geometry: { type: "LineString", coordinates: coordinates.slice(checkpoint.geometryIndex, next.geometryIndex + 1) },
        properties: { routeId: route.id, risk: route.segmentRiskLevels[checkpointIndex] ?? "unknown" },
      });
    });
  });
  return { routes, segments, checkpoints, locations };
}
