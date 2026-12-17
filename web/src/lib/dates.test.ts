import { defaultRange, isSettling, openDraft, pickDay, previousRange, rangeDays, validateRange } from "./dates";

describe("ranges", () => {
  it("defaults to the 28 days ending at the last business date, both included", () => {
    expect(defaultRange("2026-11-30")).toEqual({ from: "2026-11-03", to: "2026-11-30" });
    expect(defaultRange("2026-03-01")).toEqual({ from: "2026-02-02", to: "2026-03-01" });
    expect(rangeDays({ from: "2026-11-03", to: "2026-11-30" })).toBe(28);
  });

  it.each([
    ["one day", "2026-11-01", "2026-11-01", null],
    ["exactly 92 days", "2026-09-01", "2026-12-01", null],
    ["93 days", "2026-08-31", "2026-12-01", "Range cannot exceed 92 days"],
    ["from after to", "2026-11-30", "2026-11-01", "From must not be after To"],
    // The date fields accept typing, so a half-typed or impossible date must never reach the API.
    ["a half-typed date", "2026-11-3", "2026-11-30", "Enter dates as YYYY-MM-DD"],
    ["an impossible date", "2026-11-01", "2026-02-30", "Enter dates as YYYY-MM-DD"],
    ["a missing date", "", "2026-11-01", "Pick a start and an end date"],
  ])("validates %s", (_name, from, to, error) => {
    expect(validateRange({ from, to })).toBe(error);
  });

  it.each([
    ["the period of the same length ending the day before", "2026-11-03", "2026-11-30", "2026-10-06", "2026-11-02"],
    ["a single day across a month", "2026-03-01", "2026-03-01", "2026-02-28", "2026-02-28"],
    ["a year boundary", "2026-01-01", "2026-01-10", "2025-12-22", "2025-12-31"],
    ["a leap day", "2028-03-01", "2028-03-02", "2028-02-28", "2028-02-29"],
  ])("previous range: %s", (_name, from, to, prevFrom, prevTo) => {
    expect(previousRange({ from, to })).toEqual({ from: prevFrom, to: prevTo });
  });

  // About 2% of lines arrive 1-5 days late, so the last 6 days up to the data horizon are still settling.
  it("is settling only when the range ends inside the last 6 days", () => {
    expect(isSettling({ from: "2026-11-01", to: "2026-11-25" }, "2026-11-30")).toBe(true);
    expect(isSettling({ from: "2026-11-01", to: "2026-11-24" }, "2026-11-30")).toBe(false);
  });
});

describe("picking a range in the calendar", () => {
  const max = "2026-11-30";

  it("picks the start, then the end, swapping an earlier end, and restarts on the next pick", () => {
    const started = pickDay(openDraft({ from: "2026-11-03", to: "2026-11-30" }, "start"), "2026-11-20", max);
    expect(started).toEqual({ from: "2026-11-20", to: null, editing: "end" });
    expect(pickDay(started!, "2026-11-25", max)).toEqual({ from: "2026-11-20", to: "2026-11-25", editing: "start" });
    const swapped = pickDay(started!, "2026-11-02", max);
    expect(swapped).toEqual({ from: "2026-11-02", to: "2026-11-20", editing: "start" });
    expect(pickDay(swapped!, "2026-11-10", max)).toEqual({ from: "2026-11-10", to: null, editing: "end" });
  });

  it("moves only the end when opened from To, and refuses days after the data horizon", () => {
    const draft = openDraft({ from: "2026-11-03", to: "2026-11-30" }, "end");
    expect(pickDay(draft, "2026-11-10", max)).toEqual({ from: "2026-11-03", to: "2026-11-10", editing: "start" });
    expect(pickDay(draft, "2026-12-01", max)).toBeNull();
    expect(openDraft({ from: "2026-11-3", to: "2026-11-30" }, "end").editing).toBe("start");
  });
});
