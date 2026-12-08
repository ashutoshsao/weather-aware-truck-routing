import type { Map } from "maplibre-gl";
import { useEffect, useId, useRef, useState } from "react";

import type { ApiError, HeatmapResponse, PlanResponse } from "../api/types";
import { clockTime } from "../planner/format";
import { HeatmapLayer } from "./heatmap-layer";
import "./forecast-timeline.css";

type TimelinePlan = Pick<PlanResponse, "planId" | "origin" | "departureUtcOffsetMinutes">;

type TimelineProps = {
  plan: TimelinePlan | null;
  map: Map | null;
  beforeLayerId?: string;
  planning?: boolean;
};

type LoadState = {
  data: HeatmapResponse | null;
  loading: boolean;
  error: "expired" | "unavailable" | null;
};

const LAST_HOUR = 48;
class PlanExpired extends Error {}

function forecastTime(data: HeatmapResponse, hour: number, plan: TimelinePlan) {
  const instant = Date.parse(data.startsAt) + hour * data.stepSeconds * 1000;
  return clockTime(new Date(instant).toISOString(), plan, true);
}

async function fetchHeatmap(planId: string, signal: AbortSignal): Promise<HeatmapResponse> {
  const response = await fetch(`/api/heatmap/${encodeURIComponent(planId)}`, { signal });
  if (!response.ok) {
    const body: ApiError | null = await response.json().catch(() => null);
    if (body?.error?.code === "plan_not_found") {
      throw new PlanExpired();
    }
    throw new Error("The forecast overlay couldn’t load. Try again.");
  }
  const result: HeatmapResponse = await response.json();
  if (result.planId !== planId) throw new Error("The forecast overlay couldn’t load. Try again.");
  return result;
}

export function ForecastTimeline({ plan, ...props }: TimelineProps) {
  return plan ? <PlanTimeline key={plan.planId} plan={plan} {...props} /> : null;
}

function PlanTimeline({ plan, map, beforeLayerId, planning = false }: Omit<TimelineProps, "plan"> & {
  plan: TimelinePlan;
}) {
  const sliderId = useId();
  const layer = useRef<HeatmapLayer | null>(null);
  const [load, setLoad] = useState<LoadState>({ data: null, loading: true, error: null });
  const [attempt, setAttempt] = useState(0);
  const [hour, setHour] = useState(0);
  const [visible, setVisible] = useState(true);
  const [playing, setPlaying] = useState(false);
  const { data, loading, error } = load;

  useEffect(() => {
    const controller = new AbortController();
    fetchHeatmap(plan.planId, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setLoad({ data, loading: false, error: null });
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        const error = failure instanceof PlanExpired ? "expired" : "unavailable";
        setLoad((previous) => ({ ...previous, loading: false, error }));
      },
    );
    return () => controller.abort();
  }, [plan.planId, attempt]);

  useEffect(() => {
    if (!map || !data) return;
    const overlay = new HeatmapLayer(map, data, beforeLayerId);
    layer.current = overlay;
    return () => {
      overlay.destroy();
      layer.current = null;
    };
  }, [map, data, beforeLayerId]);

  useEffect(() => {
    layer.current?.setHour(hour);
    layer.current?.setVisible(visible);
  }, [map, data, beforeLayerId, hour, visible]);

  useEffect(() => {
    if (planning || !visible || loading || hour === LAST_HOUR) setPlaying(false);
  }, [planning, visible, loading, hour]);

  useEffect(() => {
    if (!playing || planning || loading || !visible) return;
    const timer = window.setInterval(() => setHour((value) => Math.min(value + 1, LAST_HOUR)), 650);
    return () => window.clearInterval(timer);
  }, [playing, planning, loading, visible]);

  const disabled = !data || !visible || planning;
  const missing = data?.values.filter((values) => values[hour] === null).length ?? 0;
  const timeLabel = data ? forecastTime(data, hour, plan) : "";
  const hasGaps = Boolean(data?.values.some((values) => values.includes(null)));

  function retry() {
    setLoad((previous) => ({ ...previous, loading: true, error: null }));
    setAttempt((value) => value + 1);
  }

  function togglePlayback() {
    if (hour === LAST_HOUR) setHour(0);
    setPlaying((previous) => !previous);
  }

  return (
    <section className="forecast-timeline" aria-label="Forecast timeline">
      <div className="forecast-timeline__heading">
        <label className="forecast-timeline__title" htmlFor={sliderId}>Forecast risk</label>
        <label className="forecast-timeline__toggle">
          <input type="checkbox" checked={visible} onChange={(event) => setVisible(event.currentTarget.checked)} />
          Show overlay
        </label>
      </div>
      {loading && <p className="forecast-timeline__status" role="status">Loading corridor forecast…</p>}
      {error && (
        <p className="forecast-timeline__status" role="status">
          {error === "expired"
            ? "This trip plan has expired. Plan the trip again to reload the forecast."
            : "The forecast overlay couldn’t load. Try again."}
        </p>
      )}
      <div className="forecast-timeline__controls">
        <button type="button" onClick={togglePlayback} disabled={disabled || loading}>
          {playing ? "Pause" : "Play"}
        </button>
        <div className="forecast-timeline__track">
          <input
            id={sliderId} type="range" min={0} max={LAST_HOUR} step={1} value={hour} disabled={disabled}
            aria-valuetext={timeLabel ? `Hour ${hour}, ${timeLabel}` : undefined}
            onChange={(event) => {
              setPlaying(false);
              setHour(event.currentTarget.valueAsNumber);
            }}
          />
          <div className="forecast-timeline__ticks" aria-hidden="true">
            <span>Departure</span><span>24 h</span><span>48 h</span>
          </div>
        </div>
      </div>
      {timeLabel && <p className="forecast-timeline__time">{timeLabel}</p>}
      {data && visible && (
        <div className="forecast-timeline__legend">
          <span>Lower risk</span><span className="forecast-timeline__scale" aria-hidden="true" /><span>Higher risk</span>
          {missing > 0 && <span className="forecast-timeline__gap">Forecast missing</span>}
        </div>
      )}
      {visible && data && missing === data.points.length && (
        <p className="forecast-timeline__status">No corridor forecast for this hour.</p>
      )}
      {visible && data && missing === 0 && data.values.every((values) => values[hour] === 0) && (
        <p className="forecast-timeline__status">Low forecast risk across the corridor.</p>
      )}
      {!loading && error !== "expired" && (error || hasGaps) && (
        <button type="button" onClick={retry}>Retry forecast</button>
      )}
    </section>
  );
}
