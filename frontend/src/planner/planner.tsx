import { lazy, Suspense, useEffect, useRef, useState } from "react";

import { PlannerError, planTrip } from "../api/planner";
import type { PlanRequest, PlanResponse } from "../api/types";
import { CheckpointList, RouteResults } from "./route-results";
import { focusFirstField, TripForm } from "./trip-form";

const RouteMap = lazy(() => import("../map/route-map").then((module) => ({ default: module.RouteMap })));

export function Planner() {
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState<number | null>(null);
  const [pending, setPending] = useState(false);
  const [previous, setPrevious] = useState(false);
  const [problem, setProblem] = useState<PlannerError | null>(null);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  function selectRoute(id: string) {
    if (id !== selectedId) setCheckpoint(null);
    setSelectedId(id);
  }

  async function submit(input: PlanRequest) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setProblem(null);
    setPrevious(true);
    try {
      const next = await planTrip(input, controller.signal);
      if (controller.signal.aborted) return;
      setPlan(next);
      setSelectedId(next.recommendation.routeId ?? next.recommendation.rankedRouteIds[0] ?? next.routes[0]?.id ?? null);
      setCheckpoint(null);
      setPrevious(false);
    } catch (error) {
      if (controller.signal.aborted) return;
      const failure = error instanceof PlannerError ? error : new PlannerError("Couldn’t plan the trip. Try again.");
      setProblem(failure);
      focusFirstField(failure.fields);
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  const route = plan?.routes.find((option) => option.id === selectedId);
  return (
    <>
      <header className="site-header">
        <div className="site-header__signal" aria-hidden="true"><span /><span /><span /></div>
        <h1>Weather Route Planner</h1>
      </header>
      <main className="planner-layout">
        <aside className="planner-sidebar" aria-label="Trip inputs and results">
          <div className="planner-inputs">
            <div className="section-heading"><h2>Plan a trip</h2></div>
            <TripForm pending={pending} apiErrors={problem?.fields ?? {}} onPlan={submit}
              onEdit={() => { setProblem(null); setPrevious(true); }} />
            {problem && <p role="alert" className="planner-error">{problem.message}</p>}
            {plan && <RouteResults plan={plan} selectedId={selectedId} onSelect={selectRoute} previous={previous} />}
          </div>
          {plan && route && <CheckpointList plan={plan} route={route} activeIndex={checkpoint}
            onSelect={(index) => setCheckpoint((current) => current === index ? null : index)} />}
        </aside>
        <Suspense fallback={<section className="map-panel" aria-label="Trip map">
          <div className="map-panel__canvas" /><p className="map-panel__message" role="status">Loading map…</p>
        </section>}>
          <RouteMap plan={plan} planning={pending} selectedId={selectedId} checkpointIndex={checkpoint}
            onRoute={selectRoute} onCheckpoint={setCheckpoint} />
        </Suspense>
      </main>
      <footer className="site-footer">Forecast data from <a href="https://open-meteo.com/">Open-Meteo</a></footer>
    </>
  );
}
