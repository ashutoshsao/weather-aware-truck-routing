import type { Checkpoint, PlannedRoute, PlanResponse } from "../api/types";
import { clockTime, duration, miles, reading, RISK_COLOR, RISK_LABEL, RISK_ORDER } from "./format";

export function routeName(plan: PlanResponse, routeId: string) {
  return `Route ${plan.routes.findIndex((route) => route.id === routeId) + 1}`;
}

export function RouteResults({ plan, selectedId, onSelect, previous }: {
  plan: PlanResponse;
  selectedId: string | null;
  onSelect: (routeId: string) => void;
  previous: boolean;
}) {
  const rec = plan.recommendation;
  return (
    <section className="route-results" aria-labelledby="routes-title">
      <div className="section-heading">
        <h2 id="routes-title">Route comparison</h2>
        <span>{plan.routes.length} {plan.routes.length === 1 ? "route" : "routes"}</span>
      </div>
      <p className="plan-departure">
        {previous ? "Previous plan · " : ""}Departure {clockTime(plan.departureAt, plan)}
      </p>
      <div className={`recommendation${rec.warning ? " recommendation--warning" : ""}`} role="status">
        <strong>{rec.routeId ? "Recommended based on forecast" : "No route recommendation"}</strong>
        {rec.routeId && <span>{routeName(plan, rec.routeId)}</span>}
        {rec.warning && <p>{rec.warning}</p>}
        <p>{rec.explanation}</p>
      </div>
      {plan.routeNotice && <p className="field-note">{plan.routeNotice}</p>}
      <div className="route-results__cards">
        {plan.routes.map((route) => (
          <article key={route.id} className={`route-card${selectedId === route.id ? " route-card--selected" : ""}`}>
            <button type="button" className="route-card__select" aria-pressed={selectedId === route.id}
              onClick={() => onSelect(route.id)}>
              <span>{routeName(plan, route.id)}</span>
              {rec.routeId === route.id && <span className="route-card__badge">Recommended</span>}
              <span className="route-card__metrics">{miles(route.distanceMiles)} · {duration(route.durationSeconds)}</span>
            </button>
            <div className="risk-bar" aria-hidden="true">
              {RISK_ORDER.filter((level) => route.riskMiles[level] > 0).map((level) => (
                <span key={level} style={{ flexGrow: route.riskMiles[level], backgroundColor: RISK_COLOR[level] }} />
              ))}
            </div>
            <dl className="risk-counts">
              {RISK_ORDER.map((level) => <div key={level}>
                <dt><i aria-hidden="true" style={{ backgroundColor: RISK_COLOR[level] }} />{RISK_LABEL[level]}</dt>
                <dd>{miles(route.riskMiles[level])}</dd>
              </div>)}
            </dl>
            {route.forecastCoverage < 1 && <p className="route-card__coverage">
              {Math.floor(route.forecastCoverage * 100)}% forecast coverage
            </p>}
            <p className="route-card__freshness">{route.forecastFetchedAt
              ? `Forecast fetched ${clockTime(route.forecastFetchedAt, plan)}` : "Forecast unavailable"}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

export function checkpointReadings(point: Checkpoint) {
  return [
    ["Wind", reading(point.weather.windMph, "mph")], ["Gust", reading(point.weather.gustMph, "mph")],
    ["Rain", reading(point.weather.rainInPerHour, "in/hr")], ["Snow", reading(point.weather.snowInPerHour, "in/hr")],
  ];
}

export function CheckpointDetails({ point }: { point: Checkpoint }) {
  return (
    <div className="checkpoint-details">
      <dl>{checkpointReadings(point).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      {point.riskFactors.length > 0 && <p>Risk factors · {point.riskFactors.join(", ")}</p>}
    </div>
  );
}

export function CheckpointList({ plan, route, activeIndex, onSelect }: {
  plan: PlanResponse;
  route: PlannedRoute;
  activeIndex: number | null;
  onSelect: (index: number) => void;
}) {
  return (
    <section className="checkpoint-panel" aria-labelledby="checkpoints-title">
      <div className="section-heading">
        <h2 id="checkpoints-title">Checkpoints</h2><span>{routeName(plan, route.id)}</span>
      </div>
      <p className="field-note">Risk at arrival</p>
      <ul className="checkpoint-list">
        {route.checkpoints.map((point, index) => {
          const level = point.riskLevel ?? "unknown";
          return <li key={index}>
            <button className="checkpoint-list__button" type="button" aria-expanded={activeIndex === index}
              onClick={() => onSelect(index)}>
              <span><span className="checkpoint-list__mile">{miles(point.distanceMiles)}</span>
                <span className="checkpoint-list__time">{clockTime(point.eta, plan)}</span></span>
              <span className="risk-label"><i aria-hidden="true" style={{ backgroundColor: RISK_COLOR[level] }} />{RISK_LABEL[level]}</span>
            </button>
            {activeIndex === index && <CheckpointDetails point={point} />}
          </li>;
        })}
      </ul>
    </section>
  );
}
