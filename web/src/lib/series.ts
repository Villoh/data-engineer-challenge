// Days without data become null so charts draw a gap instead of a zero that looks like a real value.
export function gapSeries<D extends { date: string; has_data: boolean }>(days: D[], pick: (day: D) => number) {
  return days.map((day) => ({ date: day.date, value: day.has_data ? pick(day) : null }));
}
