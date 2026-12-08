import { Temporal } from "@js-temporal/polyfill";

const OFFSET = /^[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]$/;

export type DepartureChoice = { value: string; label: string };

export function scheduledDeparture(local: string, zone: string | null, explicitOffset: string): DepartureChoice[] {
  if (!local) throw new Error("Choose a departure date and time.");
  const wallTime = Temporal.PlainDateTime.from(local);
  if (!zone) {
    if (!OFFSET.test(explicitOffset)) throw new Error("Enter a UTC offset in the format −07:00 or +00:00.");
    return [{ value: `${wallTime}${explicitOffset}`, label: `UTC${explicitOffset}` }];
  }

  const earlier = wallTime.toZonedDateTime(zone, { disambiguation: "earlier" });
  const later = wallTime.toZonedDateTime(zone, { disambiguation: "later" });
  if (!earlier.toPlainDateTime().equals(wallTime) || !later.toPlainDateTime().equals(wallTime)) {
    throw new Error("Clocks skip this time at the origin. Choose another departure time.");
  }
  const choices = [earlier];
  if (!later.equals(earlier)) choices.push(later);
  return choices.map((time) => ({ value: `${wallTime}${time.offset}`, label: `UTC${time.offset}` }));
}
