import { useMemo, useState } from "react";
import type { FormEvent } from "react";

import type { IntervalMiles, Place, PlanRequest } from "../api/types";
import { scheduledDeparture } from "./departure";
import { PlaceInput } from "./place-input";

type Fields = Record<string, string[]>;
const INPUTS = ["origin", "destination", "departureAt", "cargoLbs", "intervalMiles"];

function fieldError(fields: Fields, key: string) {
  return Object.entries(fields).find(([field]) => field === key || field.startsWith(`${key}.`))?.[1][0];
}

export function focusFirstField(fields: Fields) {
  const key = INPUTS.find((field) => fieldError(fields, field));
  if (key) requestAnimationFrame(() => document.getElementById(key)?.focus());
}

export function TripForm({ onPlan, pending, apiErrors, onEdit }: {
  onPlan: (input: PlanRequest) => void;
  pending: boolean;
  apiErrors: Fields;
  onEdit: () => void;
}) {
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [mode, setMode] = useState<"now" | "scheduled">("now");
  const [wallTime, setWallTime] = useState("");
  const [offset, setOffset] = useState("");
  const [choice, setChoice] = useState("");
  const [cargo, setCargo] = useState("");
  const [interval, setInterval] = useState<IntervalMiles>(25);
  const [validation, setValidation] = useState<Fields>({});
  const errors = { ...apiErrors, ...validation };
  const departure = useMemo(() => {
    if (mode === "now") return { choices: [], error: null };
    try {
      return { choices: scheduledDeparture(wallTime, origin?.timeZone ?? null, offset.trim().replace(/^−/, "-")), error: null };
    } catch (error) {
      return { choices: [], error: error instanceof Error ? error.message : "Choose a valid departure time." };
    }
  }, [mode, wallTime, origin?.timeZone, offset]);

  function edit() {
    setValidation({});
    onEdit();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const invalid: Fields = {};
    const cargoLbs = Number(cargo);
    if (!origin) invalid.origin = ["Choose an origin from the suggestions."];
    if (!destination) invalid.destination = ["Choose a destination from the suggestions."];
    if (cargo.trim() === "" || !Number.isFinite(cargoLbs) || cargoLbs < 0 || cargoLbs > 50_000) {
      invalid.cargoLbs = ["Enter a cargo weight from 0 to 50,000 lb."];
    }

    const departureAt = mode === "now" ? "now" : departure.choices.length === 1
      ? departure.choices[0].value : departure.choices.find((item) => item.value === choice)?.value;
    if (!departureAt) invalid.departureAt = [departure.error ?? "Choose which UTC offset applies."];
    setValidation(invalid);
    if (Object.keys(invalid).length) {
      if (INPUTS.find((field) => invalid[field]) === "departureAt" && departure.choices.length > 1) {
        requestAnimationFrame(() => document.getElementById("departure-offset")?.focus());
      } else {
        focusFirstField(invalid);
      }
    }
    if (origin && destination && departureAt && !Object.keys(invalid).length) {
      onPlan({ origin, destination, cargoLbs, intervalMiles: interval, departureAt });
    }
  }

  const departureError = fieldError(errors, "departureAt");
  const cargoError = fieldError(errors, "cargoLbs");
  const intervalError = fieldError(errors, "intervalMiles");
  return (
    <form className="trip-form" onSubmit={submit} noValidate aria-busy={pending}>
      <PlaceInput id="origin" label="Origin" place={origin} error={fieldError(errors, "origin")}
        onPlace={(place) => { setOrigin(place); setChoice(""); edit(); }} />
      <PlaceInput id="destination" label="Destination" place={destination} error={fieldError(errors, "destination")}
        onPlace={(place) => { setDestination(place); edit(); }} />
      <div className="field">
        <label htmlFor="departure-mode">Departure</label>
        <select id="departure-mode" value={mode} onChange={(event) => {
          setMode(event.currentTarget.value === "now" ? "now" : "scheduled");
          setChoice("");
          edit();
        }}>
          <option value="now">Leave now</option>
          <option value="scheduled">Schedule departure</option>
        </select>
        {mode === "scheduled" && <>
          <label className="field__detail" htmlFor="departureAt">
            Local departure time{origin?.timeZone ? ` · ${origin.timeZone}` : ""}
          </label>
          <input id="departureAt" type="datetime-local" value={wallTime} aria-invalid={Boolean(departureError)}
            aria-describedby={departureError ? "departure-error" : undefined}
            onChange={(event) => { setWallTime(event.currentTarget.value); setChoice(""); edit(); }} />
          {origin && !origin.timeZone && <>
            <label className="field__detail" htmlFor="departure-offset">UTC offset</label>
            <input id="departure-offset" type="text" placeholder="−07:00" value={offset} maxLength={6}
              onChange={(event) => { setOffset(event.currentTarget.value); edit(); }} />
          </>}
          {departure.choices.length > 1 && <>
            <label className="field__detail" htmlFor="departure-offset">This local time occurs twice. Choose the offset.</label>
            <select id="departure-offset" value={choice} onChange={(event) => { setChoice(event.currentTarget.value); edit(); }}>
              <option value="">Choose an offset</option>
              {departure.choices.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          </>}
        </>}
        {departureError && <p className="field-error" id="departure-error">{departureError}</p>}
      </div>
      <div className="trip-form__row">
        <div className="field">
          <label htmlFor="cargoLbs">Cargo weight (lb)</label>
          <input id="cargoLbs" type="number" min="0" max="50000" step="any" placeholder="42,000" value={cargo}
            aria-invalid={Boolean(cargoError)} aria-describedby={cargoError ? "cargo-error cargo-note" : "cargo-note"}
            onChange={(event) => { setCargo(event.currentTarget.value); edit(); }} />
          {cargoError && <p className="field-error" id="cargo-error">{cargoError}</p>}
        </div>
        <div className="field">
          <label htmlFor="intervalMiles">Checkpoint spacing</label>
          <select id="intervalMiles" value={interval} aria-invalid={Boolean(intervalError)}
            aria-describedby={intervalError ? "interval-error" : undefined}
            onChange={(event) => { setInterval(Number(event.currentTarget.value) as IntervalMiles); edit(); }}>
            <option value="10">10 mi</option><option value="25">25 mi</option><option value="50">50 mi</option>
          </select>
          {intervalError && <p className="field-error" id="interval-error">{intervalError}</p>}
        </div>
      </div>
      <p id="cargo-note" className="field-note">Routing adds an estimated 35,000 lb for the empty truck and trailer.</p>
      <button className="primary-button" type="submit" disabled={pending}>{pending ? "Planning trip…" : "Plan trip"}</button>
    </form>
  );
}
