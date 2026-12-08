import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";

import { searchPlaces } from "../api/planner";
import type { Place } from "../api/types";

type PlaceInputProps = {
  id: "origin" | "destination";
  label: string;
  place: Place | null;
  onPlace: (place: Place | null) => void;
  error?: string;
};

export function PlaceInput({ id, label, place, onPlace, error }: PlaceInputProps) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [match, setMatch] = useState<{ query: string; places: Place[]; failed: boolean }>();
  const query = text.trim();
  const searching = !place && query.length >= 2;
  const current = match?.query === query ? match : undefined;
  const suggestions = current?.places ?? [];
  const expanded = searching && open;
  const listId = `${id}-suggestions`;
  const optionId = (index: number) => `${listId}-${index}`;

  useEffect(() => {
    if (!searching) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchPlaces(query, controller.signal).then(
        ({ suggestions }) => {
          if (!controller.signal.aborted) setMatch({ query, places: suggestions, failed: false });
        },
        () => {
          if (!controller.signal.aborted) setMatch({ query, places: [], failed: true });
        },
      );
    }, 230);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query, searching]);

  function select(index: number) {
    const item = suggestions[index];
    if (!item) return;
    onPlace(item);
    setText(item.label);
    setOpen(false);
    setActive(-1);
  }

  function keys(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      setOpen(false);
      setActive(-1);
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && searching && suggestions.length) {
      event.preventDefault();
      const last = suggestions.length - 1;
      setOpen(true);
      setActive((previous) => event.key === "ArrowDown"
        ? (previous < last ? previous + 1 : 0)
        : (previous > 0 ? previous - 1 : last));
    } else if (event.key === "Enter" && expanded && active >= 0) {
      event.preventDefault();
      select(active);
    }
  }

  return (
    <div className="field place-field">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="search" role="combobox" autoComplete="off" value={text}
        placeholder="City or street address"
        aria-autocomplete="list" aria-expanded={expanded} aria-controls={listId}
        aria-activedescendant={expanded && suggestions[active] ? optionId(active) : undefined}
        aria-invalid={Boolean(error)} aria-describedby={error ? `${id}-error` : undefined}
        onFocus={() => setOpen(true)} onBlur={() => { setOpen(false); setActive(-1); }} onKeyDown={keys}
        onChange={(event) => {
          onPlace(null);
          setText(event.currentTarget.value);
          setActive(-1);
          setOpen(true);
        }} />
      <div className="place-field__popup" hidden={!expanded}>
        <ul id={listId} role="listbox" aria-label={`${label} suggestions`}>
          {suggestions.map((item, index) => (
            <li role="option" id={optionId(index)} key={`${item.label}-${item.position.join(",")}-${index}`}
              aria-selected={active === index} onPointerDown={(event) => event.preventDefault()}
              onClick={() => select(index)}>{item.label}</li>
          ))}
        </ul>
        {suggestions.length === 0 && <p role="status">{
          !current ? "Searching addresses…" : current.failed ? "Address lookup failed. Edit the search to try again." : "No matching places."
        }</p>}
      </div>
      {error && <p className="field-error" id={`${id}-error`}>{error}</p>}
    </div>
  );
}
