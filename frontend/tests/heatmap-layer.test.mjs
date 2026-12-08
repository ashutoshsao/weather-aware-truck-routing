import assert from "node:assert/strict";
import test from "node:test";

import { HeatmapLayer } from "../src/map/heatmap-layer.ts";

test("scrubbing 49 frames reuses one grid and only paints the latest queued hour", (context) => {
  const frames = [];
  const paint = [];
  const layers = new Map([["routes", {}]]);
  const sources = new Map();
  const sourceCalls = [];
  const layerOrder = [];
  context.mock.method(globalThis, "fetch");
  const savedRAF = globalThis.requestAnimationFrame;
  globalThis.requestAnimationFrame = (paint) => frames.push(paint);
  context.after(() => {
    if (savedRAF) globalThis.requestAnimationFrame = savedRAF;
    else delete globalThis.requestAnimationFrame;
  });

  const map = {
    on() {},
    off() {},
    isStyleLoaded: () => true,
    getLayer: (id) => layers.get(id),
    getSource: (id) => sources.get(id),
    addSource(id, source) {
      sources.set(id, source);
      sourceCalls.push(id);
    },
    addLayer(layer, before) {
      layers.set(layer.id, layer);
      layerOrder.push(before);
    },
    removeLayer: (id) => layers.delete(id),
    removeSource: (id) => sources.delete(id),
    setPaintProperty: (...args) => paint.push(args),
  };

  const data = {
    points: Array.from({ length: 200 }, (_, i) => [-105 + i * 0.01, 39]),
    values: Array.from({ length: 200 }, () => [0, ...Array(47).fill(3), null]),
  };
  const layer = new HeatmapLayer(map, data, "routes");
  for (let hour = 1; hour <= 48; hour += 1) layer.setHour(hour);
  assert.equal(frames.length, 1);
  frames[0]();
  assert.equal(sourceCalls.length, 1);
  assert.deepEqual(layerOrder, ["routes", "routes"]);
  assert.equal(paint.length, 2);
  assert.ok(paint.every((change) => JSON.stringify(change).includes("h48")));
  const { properties } = sources.get("forecast-grid").data.features[0];
  assert.equal(properties.h0, 0);
  assert.equal(properties.h48, -1);
  assert.equal(globalThis.fetch.mock.callCount(), 0);
  layer.destroy();
  assert.equal(sources.size, 0);
  assert.deepEqual([...layers.keys()], ["routes"]);
});
