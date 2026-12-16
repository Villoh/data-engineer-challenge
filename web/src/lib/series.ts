type Day = { date: string; has_data: boolean };

// Days without data become null so charts draw a gap instead of a zero that looks like a real value.
export function gapSeries<D extends Day>(days: D[], pick: (day: D) => number) {
  return days.map((day) => ({ date: day.date, value: day.has_data ? pick(day) : null }));
}

// Charts shade these days, so a gap reads as "no data" and not as a missing bar.
export const noDataDates = (days: Day[]) => days.filter((d) => !d.has_data).map((d) => d.date);
