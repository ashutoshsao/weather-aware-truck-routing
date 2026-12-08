import type { ExpressionSpecification, GeoJSONSourceSpecification, Map } from "maplibre-gl";

import type { HeatmapResponse } from "../api/types";

const SOURCE = "forecast-grid";
const RISK = "forecast-risk";
const COVERAGE = "forecast-grid-gaps";

function sourceFor(data: HeatmapResponse): GeoJSONSourceSpecification {
  return {
    type: "geojson",
    data: {
      type: "FeatureCollection",
      features: data.points.map((coordinates, index) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates },
        properties: Object.fromEntries(
          data.values[index].map((value, hour) => [`h${hour}`, value ?? -1]),
        ),
      })),
    },
  };
}

function weight(hour: number): ExpressionSpecification {
  return ["/", ["max", 0, ["number", ["get", `h${hour}`], -1]], 4];
}

function gapOpacity(hour: number): ExpressionSpecification {
  return ["case", ["==", ["get", `h${hour}`], -1], 0.65, 0];
}

export class HeatmapLayer {
  private readonly map: Map;
  private readonly beforeLayerId?: string;
  private readonly source: GeoJSONSourceSpecification;
  private hour = 0;
  private visible = true;
  private frame: number | null = null;

  constructor(map: Map, data: HeatmapResponse, beforeLayerId?: string) {
    this.map = map;
    this.beforeLayerId = beforeLayerId;
    this.source = sourceFor(data);
    map.on("styledata", this.attach);
    map.on("load", this.attach);
    map.on("idle", this.attach);
    this.attach();
  }

  setHour(hour: number) {
    if (this.hour === hour) return;
    this.hour = hour;
    if (this.frame !== null) return;

    this.frame = requestAnimationFrame(() => {
      this.frame = null;
      if (!this.map.getLayer(RISK)) return;
      this.map.setPaintProperty(RISK, "heatmap-weight", weight(this.hour));
      this.map.setPaintProperty(COVERAGE, "circle-opacity", gapOpacity(this.hour));
    });
  }

  setVisible(visible: boolean) {
    if (this.visible === visible) return;
    this.visible = visible;
    for (const id of [RISK, COVERAGE]) {
      if (this.map.getLayer(id)) {
        this.map.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
      }
    }
  }

  destroy() {
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.map.off("styledata", this.attach);
    this.map.off("load", this.attach);
    this.map.off("idle", this.attach);
    for (const id of [COVERAGE, RISK]) {
      if (this.map.getLayer(id)) this.map.removeLayer(id);
    }
    if (this.map.getSource(SOURCE)) this.map.removeSource(SOURCE);
  }

  private attach = () => {
    if (!this.map.isStyleLoaded() || this.map.getSource(SOURCE)) return;
    const before = this.beforeLayerId && this.map.getLayer(this.beforeLayerId) ? this.beforeLayerId : undefined;
    const visibility = this.visible ? "visible" : "none";
    this.map.addSource(SOURCE, this.source);
    this.map.addLayer({
      id: RISK,
      type: "heatmap",
      source: SOURCE,
      layout: { visibility },
      paint: {
        "heatmap-weight": weight(this.hour),
        "heatmap-radius": ["interpolate", ["exponential", 2], ["zoom"], 3, 9, 5, 15, 8, 43, 10, 76],
        "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 3, 0.75, 8, 1.5],
        "heatmap-color": [
          "interpolate", ["linear"], ["heatmap-density"],
          0, "rgba(248, 188, 84, 0)", 0.15, "rgba(248, 188, 84, 0.50)",
          0.52, "#ee7852", 1, "#bf3047",
        ],
        "heatmap-opacity": 0.78,
      },
    }, before);
    this.map.addLayer({
      id: COVERAGE,
      type: "circle",
      source: SOURCE,
      layout: { visibility },
      paint: { "circle-color": "#687b89", "circle-radius": 3, "circle-opacity": gapOpacity(this.hour) },
    }, before);
  };
}
