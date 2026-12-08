export type Position = [longitude: number, latitude: number];
export type IntervalMiles = 10 | 25 | 50;

export type Place = {
  label: string;
  position: Position;
  timeZone: string | null;
};

export type GeocodeResponse = { suggestions: Place[] };

export type PlanRequest = {
  origin: Place;
  destination: Place;
  departureAt: string;
  cargoLbs: number;
  intervalMiles?: IntervalMiles;
};

export type RiskLevel = "low" | "moderate" | "high" | "severe" | "no_travel";
export type RiskFactor = "wind" | "rain" | "snow";

export type Checkpoint = {
  position: Position;
  geometryIndex: number;
  distanceMiles: number;
  elapsedDrivingSeconds: number;
  eta: string;
  weather: {
    windMph: number | null;
    gustMph: number | null;
    rainInPerHour: number | null;
    snowInPerHour: number | null;
    fetchedAt: string | null;
  };
  riskLevel: RiskLevel | null;
  riskFactors: RiskFactor[];
};

export type PlannedRoute = {
  id: string;
  geometry: { type: "LineString"; coordinates: Position[] };
  distanceMiles: number;
  durationSeconds: number;
  checkpoints: Checkpoint[];
  segmentRiskLevels: (RiskLevel | null)[];
  riskMiles: Record<RiskLevel | "unknown", number>;
  forecastCoverage: number;
  forecastFetchedAt: string | null;
  averageRisk: number | null;
};

export type PlanResponse = {
  planId: string;
  departureAt: string;
  departureUtcOffsetMinutes: number;
  origin: Place;
  destination: Place;
  cargoLbs: number;
  intervalMiles: IntervalMiles;
  routes: PlannedRoute[];
  routeNotice: string | null;
  recommendation: {
    routeId: string | null;
    rankedRouteIds: string[];
    partialRouteIds: string[];
    explanation: string;
    warning: string | null;
  };
};

export type ApiError = {
  error: {
    code:
      | "invalid_input"
      | "plan_not_found"
      | "no_route"
      | "unmatched_location"
      | "routing_failed"
      | "provider_rate_limited"
      | "provider_timeout";
    message: string;
    fields?: Record<string, string[]>;
  };
};

export type HeatmapScore = 0 | 1 | 2 | 3 | 4;

export type HeatmapResponse = {
  planId: string;
  startsAt: string;
  stepSeconds: 3600;
  frameCount: 49;
  gridSpacingMiles: number;
  points: Position[];
  values: (HeatmapScore | null)[][];
  forecastFetchedAt: string | null;
};
