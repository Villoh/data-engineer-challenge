import type { DateRange } from "../api/client";

export const MAX_RANGE_DAYS = 92;
const DEFAULT_RANGE_DAYS = 28;
const DAY_MS = 86_400_000;

// "YYYY-MM-DD" parses as UTC midnight, so the arithmetic is immune to the browser timezone and DST.
const toMs = (date: string) => Date.parse(date);

export function defaultRange(lastBusinessDate: string): DateRange {
  const from = new Date(toMs(lastBusinessDate) - (DEFAULT_RANGE_DAYS - 1) * DAY_MS);
  return { from: from.toISOString().slice(0, 10), to: lastBusinessDate };
}

// Returns the message to show, or null when the range can be sent to the API.
export function validateRange({ from, to }: DateRange): string | null {
  if (!from || !to) return "Pick a start and an end date";
  if (from > to) return "From must not be after To";
  const days = (toMs(to) - toMs(from)) / DAY_MS + 1;
  if (days > MAX_RANGE_DAYS) return `Range cannot exceed ${MAX_RANGE_DAYS} days`;
  return null;
}
