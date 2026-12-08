import type { ApiError, GeocodeResponse, PlanRequest, PlanResponse } from "./types";

export class PlannerError extends Error {
  constructor(message: string, readonly fields: Record<string, string[]> = {}) {
    super(message);
  }
}

async function request<T>(url: string, options: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  if (!response.ok) {
    const result: ApiError | null = await response.json().catch(() => null);
    throw new PlannerError(result?.error?.message ?? "The planner couldn’t complete the request. Try again.",
      result?.error?.fields);
  }
  return response.json() as Promise<T>;
}

export function searchPlaces(query: string, signal: AbortSignal) {
  return request<GeocodeResponse>(`/api/geocode?q=${encodeURIComponent(query)}`, { signal });
}

export function planTrip(input: PlanRequest, signal: AbortSignal) {
  return request<PlanResponse>("/api/plan", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input), signal,
  });
}
