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

export type Edge = "start" | "end";

// The range being picked in the calendar; `to` is null while the end is pending.
export interface RangeDraft {
  from: string | null;
  to: string | null;
  editing: Edge;
}

// Opening from To with a valid range moves only the end; otherwise picking starts with the start.
export const openDraft = (range: DateRange, edge: Edge): RangeDraft =>
  validateRange(range) ? { from: null, to: null, editing: "start" } : { ...range, editing: edge };

// One click or Enter on `day`: null for a day after the data horizon. Picking the start leaves the end
// pending; picking the end completes the range (swapping the ends if it is earlier); the next pick restarts.
export function pickDay(draft: RangeDraft, day: string, max: string): RangeDraft | null {
  if (day > max) return null;
  if (draft.editing === "start" || draft.from === null) return { from: day, to: null, editing: "end" };
  const [from, to] = day < draft.from ? [day, draft.from] : [draft.from, day];
  return { from, to, editing: "start" };
}
