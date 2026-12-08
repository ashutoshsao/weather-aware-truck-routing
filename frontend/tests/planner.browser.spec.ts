import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

import type { Checkpoint, HeatmapResponse, Place, PlannedRoute, PlanRequest, PlanResponse, Position } from "../src/api/types";

const ORIGIN: Place = { label: "Denver, CO", position: [-104.99, 39.74], timeZone: "America/Denver" };
const DESTINATION: Place = { label: "Salt Lake City, UT", position: [-111.89, 40.76], timeZone: "America/Denver" };
const START = "2026-12-08T15:00:00Z";
const FETCHED = "2026-12-08T14:30:00Z";

function point(position: Position, index: number, riskLevel: Checkpoint["riskLevel"]): Checkpoint {
  return {
    position, geometryIndex: index * 2, distanceMiles: index * 25, elapsedDrivingSeconds: index * 1900,
    eta: new Date(Date.parse(START) + index * 1_900_000).toISOString(), riskLevel,
    riskFactors: riskLevel === "no_travel" ? ["wind"] : [],
    weather: { windMph: riskLevel === "no_travel" ? 57 : 10, gustMph: null,
      rainInPerHour: 0, snowInPerHour: riskLevel === null ? null : 0, fetchedAt: FETCHED },
  };
}

function route(id: string, latitude: number, risk: Checkpoint["riskLevel"]): PlannedRoute {
  const middle: Position = [-108.5, latitude];
  return {
    id, distanceMiles: 50, durationSeconds: 3800,
    geometry: { type: "LineString", coordinates: [ORIGIN.position, [-106.3, latitude + 0.1], middle,
      [-110.5, latitude + 0.2], DESTINATION.position] },
    checkpoints: [point(ORIGIN.position, 0, "low"), point(middle, 1, risk), point(DESTINATION.position, 2, "low")],
    segmentRiskLevels: [risk, risk],
    riskMiles: { low: risk === "low" ? 50 : 0, moderate: 0, high: 0, severe: 0,
      no_travel: risk === "no_travel" ? 50 : 0, unknown: risk === null ? 50 : 0 },
    forecastCoverage: risk === null ? 0 : 1, forecastFetchedAt: FETCHED,
    averageRisk: risk === null ? null : risk === "no_travel" ? 4 : 0,
  };
}

function result(planId: string, unsuited = false): PlanResponse {
  return {
    planId, origin: ORIGIN, destination: DESTINATION, departureAt: START, departureUtcOffsetMinutes: -420,
    cargoLbs: 42_000, intervalMiles: 25,
    routes: unsuited ? [route("route-1", 41.5, "no_travel")] : [
      route("route-1", 41.5, "no_travel"), route("route-2", 39.4, "low"), route("route-3", 42, null),
    ],
    routeNotice: unsuited ? "1 distinct truck route found." : null,
    recommendation: unsuited ? {
      routeId: null, rankedRouteIds: ["route-1"], partialRouteIds: [], explanation: "Only one complete forecast.",
      warning: "Every route with complete forecast coverage has No Travel miles.",
    } : {
      routeId: "route-2", rankedRouteIds: ["route-2", "route-1"], partialRouteIds: ["route-3"],
      explanation: "Route 2 has the fewest No Travel miles.", warning: null,
    },
  };
}

function forecast(planId: string): HeatmapResponse {
  return {
    planId, startsAt: START, stepSeconds: 3600, frameCount: 49, gridSpacingMiles: 15, forecastFetchedAt: FETCHED,
    points: Array.from({ length: 200 }, (_, i) => [-110 + (i % 20) * 0.3, 39 + Math.floor(i / 20) * 0.17]),
    values: Array.from({ length: 200 }, (_, i) => Array.from({ length: 49 }, (_, hour) =>
      i % 25 === 0 ? null : hour % 2 ? 3 : 0)),
  };
}

async function bootstrap(page: Page) {
  await page.route("https://tiles.openfreemap.org/styles/positron", (request) => request.fulfill({
    json: { version: 8, sources: {}, layers: [{ id: "background", type: "background",
      paint: { "background-color": "#e8ecee" } }] },
  }));
  await page.route("**/api/geocode?*", (request) => {
    const q = new URL(request.request().url()).searchParams.get("q") ?? "";
    return request.fulfill({ json: { suggestions: [/den/i.test(q) ? ORIGIN : DESTINATION] } });
  });
}

async function fillTrip(page: Page) {
  for (const [field, query, label] of [
    ["Origin", "Den", ORIGIN.label], ["Destination", "Salt", DESTINATION.label],
  ]) {
    const input = page.getByRole("combobox", { name: field, exact: true });
    await input.fill(query);
    await expect(page.getByRole("option", { name: label })).toBeVisible();
    await input.press("ArrowDown");
    await input.press("Enter");
    await expect(input).toHaveValue(label);
  }
  await page.getByLabel("Cargo weight (lb)").fill("42000");
}

test("compares routes, inspects a No Travel checkpoint and scrubs a full forecast without refetching", async ({ page }) => {
  await bootstrap(page);
  const errors: Error[] = [];
  page.on("pageerror", (error) => errors.push(error));
  let calls = 0;
  await page.route("**/api/plan", (request) => {
    const input = request.request().postDataJSON() as PlanRequest;
    expect(input).toEqual({ origin: ORIGIN, destination: DESTINATION, cargoLbs: 42_000, intervalMiles: 25, departureAt: "now" });
    return request.fulfill({ status: 201, json: result("first") });
  });
  await page.route("**/api/heatmap/first", (request) => {
    calls += 1;
    return request.fulfill({ json: forecast("first") });
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Weather Route Planner" })).toBeVisible();
  await fillTrip(page);
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByText("Recommended based on forecast")).toBeVisible();
  await expect(page.getByRole("button", { name: /Route 2.*Recommended/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("0% forecast coverage")).toBeVisible();
  await page.getByRole("button", { name: /Route 1.*50 mi/ }).click();
  const checkpoint = page.getByRole("button", { name: /25 mi.*No Travel/ });
  await checkpoint.click();
  await expect(page.locator(".maplibregl-popup")).toContainText("57 mph");
  await expect(page.locator(".maplibregl-popup")).toContainText("Risk factors · wind");
  const slider = page.getByRole("slider", { name: "Forecast risk" });
  await expect(slider).toBeEnabled();
  await slider.focus();
  await slider.press("End");
  await expect(slider).toHaveValue("48");
  await expect(slider).toHaveAttribute("aria-valuetext", /^Hour 48/);
  await slider.press("Home");
  await slider.press("ArrowRight");
  await expect(slider).toHaveValue("1");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect(slider).not.toHaveValue("1");
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(checkpoint).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByText("Map tiles are unavailable.", { exact: false })).toHaveCount(0);
  expect(calls).toBe(1);
  expect(errors).toEqual([]);
});

test("keeps mobile results usable on a failed replan and distinguishes a missing recommendation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await bootstrap(page);
  let submissions = 0;
  await page.route("**/api/plan", (request) => {
    submissions += 1;
    return submissions === 1 ? request.fulfill({ status: 201, json: result("mobile", true) })
      : request.fulfill({ status: 504, json: { error: { code: "provider_timeout", message: "The route provider timed out." } } });
  });
  await page.route("**/api/heatmap/mobile", (request) => request.fulfill({ status: 503, json: {} }));
  await page.goto("/");
  await fillTrip(page);
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByText("No route recommendation")).toBeVisible();
  await expect(page.getByText("1 distinct truck route found.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry forecast" })).toBeVisible();
  await expect(page.getByRole("button", { name: /25 mi.*No Travel/ })).toBeVisible();
  expect(await page.locator("body").evaluate((body) => body.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByRole("alert")).toHaveText("The route provider timed out.");
  await expect(page.getByText(/Previous plan · Departure/)).toBeVisible();
  await expect(page.getByText("No route recommendation")).toBeVisible();
});

test("asks for the repeated-hour offset and rejects the skipped clock hour before submitting", async ({ page }) => {
  await bootstrap(page);
  const submitted: PlanRequest[] = [];
  await page.route("**/api/plan", (request) => {
    submitted.push(request.request().postDataJSON());
    return request.fulfill({ status: 201, json: result("scheduled") });
  });
  await page.route("**/api/heatmap/scheduled", (request) => request.fulfill({ json: forecast("scheduled") }));
  await page.goto("/");
  await fillTrip(page);
  await page.getByLabel("Departure", { exact: true }).selectOption("scheduled");
  const time = page.getByLabel(/Local departure time/);
  await time.fill("2026-03-08T02:30");
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByText(/Clocks skip this time/)).toBeVisible();
  await expect(time).toBeFocused();
  await time.fill("2026-11-01T01:30");
  const offset = page.getByLabel(/This local time occurs twice/);
  await expect(offset).toBeVisible();
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByText("Choose which UTC offset applies.")).toBeVisible();
  expect(submitted).toHaveLength(0);
  await offset.selectOption({ label: "UTC-07:00" });
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByText("Recommended based on forecast")).toBeVisible();
  expect(submitted[0].departureAt).toBe("2026-11-01T01:30:00-07:00");
});

test("ignores stale address and heatmap responses when a newer choice is ready", async ({ page }) => {
  await bootstrap(page);
  let releaseSearch: () => void = () => {};
  const oldSearch = new Promise<void>((resolve) => { releaseSearch = resolve; });
  let releaseForecast: () => void = () => {};
  const oldForecast = new Promise<void>((resolve) => { releaseForecast = resolve; });
  await page.route("**/api/geocode?q=Da", async (request) => {
    await oldSearch;
    await request.fulfill({ json: { suggestions: [{ ...ORIGIN, label: "Dallas, TX" }] } }).catch(() => {});
  });
  let plans = 0;
  await page.route("**/api/plan", (request) => {
    plans += 1;
    return request.fulfill({ status: 201, json: result(plans === 1 ? "older" : "newer", plans > 1) });
  });
  await page.route("**/api/heatmap/older", async (request) => {
    await oldForecast;
    await request.fulfill({ json: { ...forecast("older"), startsAt: "2026-12-10T15:00:00Z" } }).catch(() => {});
  });
  await page.route("**/api/heatmap/newer", (request) => request.fulfill({ json: forecast("newer") }));
  await page.goto("/");

  const staleQuery = page.waitForRequest("**/api/geocode?q=Da");
  await page.getByRole("combobox", { name: "Origin", exact: true }).fill("Da");
  await staleQuery;
  await fillTrip(page);
  releaseSearch();
  await expect(page.getByRole("combobox", { name: "Origin", exact: true })).toHaveValue(ORIGIN.label);
  const staleGrid = page.waitForRequest("**/api/heatmap/older");
  await page.getByRole("button", { name: "Plan trip" }).click();
  await staleGrid;
  await expect(page.getByText("Recommended based on forecast")).toBeVisible();
  await page.getByRole("button", { name: "Plan trip" }).click();
  await expect(page.getByText("No route recommendation")).toBeVisible();
  const slider = page.getByRole("slider", { name: "Forecast risk" });
  await expect(slider).toHaveAttribute("aria-valuetext", /Dec 8/);
  releaseForecast();
  await expect(slider).toHaveAttribute("aria-valuetext", /Dec 8/);
});
