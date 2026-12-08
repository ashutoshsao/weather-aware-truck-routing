import type { PlanResponse, RiskLevel } from "../api/types";

export type DisplayRisk = RiskLevel | "unknown";
export const RISK_ORDER: readonly DisplayRisk[] = ["low", "moderate", "high", "severe", "no_travel", "unknown"];
export const RISK_LABEL: Record<DisplayRisk, string> = {
  low: "Low", moderate: "Moderate", high: "High", severe: "Severe", no_travel: "No Travel", unknown: "Unknown",
};
export const RISK_COLOR: Record<DisplayRisk, string> = {
  low: "#2f8169", moderate: "#9b6c0d", high: "#b94e29", severe: "#b52b44", no_travel: "#6b254b", unknown: "#637687",
};

const milesFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const amountFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

export function miles(distance: number) {
  return distance > 0 && distance < 0.1 ? "<0.1 mi" : `${milesFormatter.format(distance)} mi`;
}

export function duration(seconds: number) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${String(minutes % 60).padStart(2, "0")} min` : `${minutes} min`;
}

export function reading(value: number | null, unit: string) {
  return value === null ? "Unavailable" : `${amountFormatter.format(value)} ${unit}`;
}

export function clockTime(timestamp: string, plan: Pick<PlanResponse, "origin" | "departureUtcOffsetMinutes">,
  includeWeekday = false) {
  const zone = plan.origin.timeZone;
  const offset = zone ? 0 : plan.departureUtcOffsetMinutes;
  const date = new Date(Date.parse(timestamp) + offset * 60_000);
  const label = new Intl.DateTimeFormat("en-US", {
    weekday: includeWeekday ? "short" : undefined,
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    timeZone: zone ?? "UTC", timeZoneName: zone ? "short" : undefined,
  }).format(date);
  if (zone) return label;
  if (offset === 0) return `${label} UTC`;
  const hours = String(Math.floor(Math.abs(offset) / 60)).padStart(2, "0");
  const minutes = String(Math.abs(offset) % 60).padStart(2, "0");
  return `${label} UTC${offset < 0 ? "−" : "+"}${hours}:${minutes}`;
}
