import {
  AttributionControl, LngLatBounds, Map as MapLibreMap, NavigationControl, Popup,
} from "maplibre-gl";
import type { ExpressionSpecification, GeoJSONSource, MapMouseEvent, StyleSpecification } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

import type { PlanResponse } from "../api/types";
import { clockTime, miles, RISK_COLOR, RISK_LABEL, RISK_ORDER } from "../planner/format";
import { CheckpointDetails } from "../planner/route-results";
import { ForecastTimeline } from "./forecast-timeline";
import { routeFeatures } from "./route-features";

const BASE = "trip-alternatives";
const ROAD_CASING = "trip-selected-casing";
const RISK = "trip-selected-risk";
const GAPS = "trip-selected-gaps";
const DOTS = "trip-checkpoint-dots";
const LABELS = "trip-route-labels";
const ROUTES_SOURCE = "trip-routes";
const SEGMENTS_SOURCE = "trip-segments";
const CHECKPOINT_SOURCE = "trip-checkpoints";
const BACKGROUND: StyleSpecification = {
  version: 8, sources: {}, layers: [{ id: "fallback-background", type: "background", paint: { "background-color": "#e8eef0" } }],
};

const riskColor: ExpressionSpecification = [
  "match", ["get", "risk"],
  "low", RISK_COLOR.low, "moderate", RISK_COLOR.moderate, "high", RISK_COLOR.high,
  "severe", RISK_COLOR.severe, "no_travel", RISK_COLOR.no_travel, RISK_COLOR.unknown,
];

function selectionFilter(selected: string | null): ExpressionSpecification {
  return ["==", ["get", "routeId"], selected ?? ""];
}

function setRouteSelection(map: MapLibreMap, selected: string | null) {
  const selection = selectionFilter(selected);
  map.setFilter(ROAD_CASING, selection);
  map.setFilter(RISK, ["all", selection, ["!=", ["get", "risk"], "unknown"]]);
  map.setFilter(GAPS, ["all", selection, ["==", ["get", "risk"], "unknown"]]);
  map.setFilter(DOTS, selection);
}

function addTripLayers(map: MapLibreMap, data: ReturnType<typeof routeFeatures>) {
  map.addSource(ROUTES_SOURCE, { type: "geojson", data: data.routes });
  map.addSource(SEGMENTS_SOURCE, { type: "geojson", data: data.segments });
  map.addSource(CHECKPOINT_SOURCE, { type: "geojson", data: data.checkpoints });
  map.addLayer({ id: BASE, type: "line", source: ROUTES_SOURCE,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["case", ["get", "recommended"], "#355c72", "#637887"], "line-width": 4, "line-opacity": 0.78 } });
  map.addLayer({ id: ROAD_CASING, type: "line", source: ROUTES_SOURCE, filter: selectionFilter(null),
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": "#fbfdff", "line-width": 10 } });
  map.addLayer({ id: RISK, type: "line", source: SEGMENTS_SOURCE, filter: selectionFilter(null),
    layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": riskColor, "line-width": 6 } });
  map.addLayer({ id: GAPS, type: "line", source: SEGMENTS_SOURCE, filter: selectionFilter(null),
    layout: { "line-cap": "butt", "line-join": "round" },
    paint: { "line-color": RISK_COLOR.unknown, "line-width": 5, "line-dasharray": [1.2, 1] } });
  map.addLayer({ id: DOTS, type: "circle", source: CHECKPOINT_SOURCE, filter: selectionFilter(null),
    paint: { "circle-radius": 5.2, "circle-color": riskColor, "circle-stroke-color": "#fff", "circle-stroke-width": 2 } });
  if (map.getStyle().glyphs) {
    map.addLayer({ id: LABELS, type: "symbol", source: ROUTES_SOURCE,
      layout: {
        "symbol-placement": "line-center", "text-field": ["get", "label"], "text-size": 11,
        "text-font": ["Noto Sans Regular"], "text-rotation-alignment": "viewport", "text-offset": [0, -1.3],
      }, paint: { "text-color": "#173248", "text-halo-width": 2, "text-halo-color": "#fff" } });
  }
}

function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

type Props = {
  plan: PlanResponse | null;
  selectedId: string | null;
  checkpointIndex: number | null;
  planning: boolean;
  onRoute: (id: string) => void;
  onCheckpoint: (index: number | null) => void;
};

export function RouteMap({ plan, selectedId, checkpointIndex, planning, onRoute, onCheckpoint }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const actions = useRef({ onRoute, onCheckpoint });
  actions.current = { onRoute, onCheckpoint };
  const currentSelection = useRef(selectedId);
  currentSelection.current = selectedId;
  const [map, setMap] = useState<MapLibreMap | null>(null);
  const [mapStatus, setMapStatus] = useState<"loading" | "ready" | "error">("loading");
  const data = useMemo(() => routeFeatures(plan), [plan]);
  const [popupNode] = useState(() => document.createElement("div"));

  useEffect(() => {
    if (!container.current) return;
    let instance: MapLibreMap;
    try {
      instance = new MapLibreMap({
        container: container.current,
        style: "https://tiles.openfreemap.org/styles/positron",
        center: [-96.5, 38.3], zoom: 3.5, maxZoom: 17, attributionControl: false,
        canvasContextAttributes: { antialias: true },
      });
    } catch {
      setMapStatus("error");
      return;
    }
    instance.addControl(new NavigationControl({ showCompass: false }), "top-right");
    instance.addControl(new AttributionControl({ compact: true }), "bottom-right");

    let failed = false;
    let loaded = false;
    instance.on("load", () => {
      loaded = true;
      if (!failed) setMapStatus("ready");
    });
    instance.on("error", (event) => {
      if (failed) return;
      failed = true;
      setMapStatus("error");
      if (!loaded && !("sourceId" in event) && !instance.isStyleLoaded()) instance.setStyle(BACKGROUND);
    });

    function findFeature(event: MapMouseEvent) {
      const layers = [DOTS, RISK, GAPS, LABELS, BASE].filter((id) => instance.getLayer(id));
      if (layers.length === 0) return undefined;
      const { x, y } = event.point;
      const hits = instance.queryRenderedFeatures([[x - 5, y - 5], [x + 5, y + 5]], { layers });
      return hits.find((hit) => hit.layer.id === DOTS) ?? hits[0];
    }
    instance.on("mousemove", (event) => { instance.getCanvas().style.cursor = findFeature(event) ? "pointer" : ""; });
    instance.on("click", (event) => {
      const feature = findFeature(event);
      if (feature?.layer.id === DOTS) actions.current.onCheckpoint(Number(feature.properties.checkpointIndex));
      else if (feature?.properties.routeId) actions.current.onRoute(String(feature.properties.routeId));
    });
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(container.current);
    setMap(instance);
    return () => { observer.disconnect(); instance.remove(); };
  }, []);

  useEffect(() => {
    if (!map) return;
    let installed: GeoJSONSource | undefined;
    let fitted = false;

    function showRoutes(instance: MapLibreMap) {
      const existing = instance.getSource<GeoJSONSource>(ROUTES_SOURCE);
      if (existing && existing === installed) return;
      if (!existing && !instance.isStyleLoaded()) return;
      if (existing) {
        existing.setData(data.routes);
        instance.getSource<GeoJSONSource>(SEGMENTS_SOURCE)?.setData(data.segments);
        instance.getSource<GeoJSONSource>(CHECKPOINT_SOURCE)?.setData(data.checkpoints);
      } else {
        addTripLayers(instance, data);
      }
      installed = instance.getSource<GeoJSONSource>(ROUTES_SOURCE);
      setRouteSelection(instance, currentSelection.current);
      if (!fitted && data.locations.size) {
        const bounds = new LngLatBounds();
        for (const coordinates of data.locations.values()) coordinates.forEach((point) => bounds.extend(point));
        const compact = window.matchMedia("(max-width: 760px)").matches;
        instance.fitBounds(bounds, {
          padding: compact ? 42 : { top: 60, right: 70, bottom: 172, left: 70 },
          maxZoom: 12, duration: reducedMotion() ? 0 : 550,
        });
        fitted = true;
      }
    }
    let updating = false;
    const sync = () => {
      if (updating) return;
      updating = true;
      try { showRoutes(map); } finally { updating = false; }
    };
    map.on("styledata", sync);
    map.on("idle", sync);
    sync();
    return () => { map.off("styledata", sync); map.off("idle", sync); };
  }, [map, data]);

  useEffect(() => {
    if (map?.getLayer(ROAD_CASING)) setRouteSelection(map, selectedId);
  }, [map, selectedId]);

  const route = plan?.routes.find((option) => option.id === selectedId);
  const selected = checkpointIndex === null ? undefined : route?.checkpoints[checkpointIndex];
  const popupPosition = route && selected ? data.locations.get(route.id)?.[selected.geometryIndex] : undefined;

  useEffect(() => {
    if (!map || !popupPosition) return;
    const popup = new Popup({ offset: 10, closeOnClick: false, focusAfterOpen: false, maxWidth: "276px" })
      .setLngLat(popupPosition).setDOMContent(popupNode).addTo(map);
    if (!map.getBounds().contains(popupPosition)) {
      map.easeTo({ center: popupPosition, duration: reducedMotion() ? 0 : 350 });
    }
    const close = () => actions.current.onCheckpoint(null);
    popup.on("close", close);
    return () => { popup.off("close", close); popup.remove(); };
  }, [map, popupNode, popupPosition]);

  return (
    <section className="map-panel" aria-label="Trip map">
      <div className="map-panel__canvas" ref={container} />
      {mapStatus !== "ready" && <p className="map-panel__message" role="status">
        {mapStatus === "loading" ? "Loading map…" : "Map tiles are unavailable. Route details are still available."}
      </p>}
      {plan && <div className="map-panel__legend" aria-label="Risk at arrival legend">
        <strong>Risk at arrival</strong>
        {RISK_ORDER.map((level) => <span className="risk-label" key={level}>
          <i aria-hidden="true" style={{ backgroundColor: RISK_COLOR[level] }} />{RISK_LABEL[level]}
        </span>)}
      </div>}
      <div className="map-panel__timeline">
        <ForecastTimeline plan={plan} map={map} beforeLayerId={BASE} planning={planning} />
      </div>
      {plan && selected && createPortal(<div className="checkpoint-popup">
        <strong>{miles(selected.distanceMiles)} · {RISK_LABEL[selected.riskLevel ?? "unknown"]}</strong>
        <p>{clockTime(selected.eta, plan)}</p>
        <CheckpointDetails point={selected} />
      </div>, popupNode)}
    </section>
  );
}
