// Pure calendar arithmetic on "YYYY-MM-DD" strings, in UTC so the browser timezone never shifts a day.
const DAY_MS = 86_400_000;
const toDate = (iso: string) => new Date(`${iso}T00:00:00Z`);
const toIso = (date: Date) => date.toISOString().slice(0, 10);

export function isIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = toDate(value);
  return !Number.isNaN(date.getTime()) && toIso(date) === value;
}

export const addDays = (iso: string, days: number) => toIso(new Date(toDate(iso).getTime() + days * DAY_MS));

// Same day in another month, clamped to that month's last day (31 Jan + 1 month = 28/29 Feb).
export function addMonths(iso: string, months: number) {
  const d = toDate(iso);
  const first = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + months, 1));
  const last = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
  first.setUTCDate(Math.min(d.getUTCDate(), last));
  return toIso(first);
}

// Weeks start on Monday (en-GB, the locale of lib/format).
const weekday = (iso: string) => (toDate(iso).getUTCDay() + 6) % 7;
export const startOfWeek = (iso: string) => addDays(iso, -weekday(iso));
export const endOfWeek = (iso: string) => addDays(iso, 6 - weekday(iso));

export const monthStart = (iso: string) => `${iso.slice(0, 7)}-01`;
export const monthEnd = (iso: string) => addDays(addMonths(monthStart(iso), 1), -1);

// The month as weeks of seven cells; days of other months are null.
export function monthGrid(iso: string): (string | null)[][] {
  const first = monthStart(iso);
  const last = monthEnd(iso);
  const weeks: (string | null)[][] = [];
  for (let day = startOfWeek(first); day <= last; day = addDays(day, 7)) {
    weeks.push(Array.from({ length: 7 }, (_, i) => addDays(day, i)).map((d) => (d >= first && d <= last ? d : null)));
  }
  return weeks;
}
