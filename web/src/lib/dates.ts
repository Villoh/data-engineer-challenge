import type { DateRange } from "../api/client";
import { isIsoDate } from "./calendar";

export const MAX_RANGE_DAYS = 92;
const DEFAULT_RANGE_DAYS = 28;
const DAY_MS = 86_400_000;
// About 2% of lines arrive 1-5 days late: the last days up to the data horizon still grow.
const SETTLING_DAYS = 6;

// "YYYY-MM-DD" parses as UTC midnight, so the arithmetic is immune to the browser timezone and DST.
const toMs = (date: string) => Date.parse(date);

export function defaultRange(lastBusinessDate: string): DateRange {
  const from = new Date(toMs(lastBusinessDate) - (DEFAULT_RANGE_DAYS - 1) * DAY_MS);
  return { from: from.toISOString().slice(0, 10), to: lastBusinessDate };
}

const isoDate = (ms: number) => new Date(ms).toISOString().slice(0, 10);

export const rangeDays = ({ from, to }: DateRange) => (toMs(to) - toMs(from)) / DAY_MS + 1;

// The period of the same length that ends the day before `from`.
export function previousRange(range: DateRange): DateRange {
  const end = toMs(range.from) - DAY_MS;
  return { from: isoDate(end - (rangeDays(range) - 1) * DAY_MS), to: isoDate(end) };
}

// True when the range ends inside the days that can still receive late lines.
export const isSettling = ({ to }: DateRange, lastBusinessDate: string) =>
  (toMs(lastBusinessDate) - toMs(to)) / DAY_MS < SETTLING_DAYS;

// Returns the message to show, or null when the range can be sent to the API.
export function validateRange({ from, to }: DateRange): string | null {
  if (!from || !to) return "Pick a start and an end date";
  if (!isIsoDate(from) || !isIsoDate(to)) return "Enter dates as YYYY-MM-DD";
  if (from > to) return "From must not be after To";
  if (rangeDays({ from, to }) > MAX_RANGE_DAYS) return `Range cannot exceed ${MAX_RANGE_DAYS} days`;
  return null;
}
