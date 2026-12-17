import { change, gapSeries, noDataDates, peak } from "./series";

describe("series", () => {
  it("turns days without data into gaps but keeps a real zero", () => {
    const days = [
      { date: "2026-11-01", has_data: true, sales: 0 },
      { date: "2026-11-02", has_data: false, sales: 0 },
    ];
    expect(gapSeries(days, (d) => d.sales)).toEqual([
      { date: "2026-11-01", value: 0 },
      { date: "2026-11-02", value: null },
    ]);
    expect(noDataDates(days)).toEqual(["2026-11-02"]);
  });

  it("changes as a ratio against the previous value, null when there is none", () => {
    expect(change(150, 100)).toBe(0.5);
    expect(change(10, 0)).toBeNull();
  });

  it("finds the highest day, skipping gaps, and none when every day is a gap", () => {
    const data = [
      { date: "2026-11-01", value: 5 },
      { date: "2026-11-02", value: null },
      { date: "2026-11-03", value: 9 },
      { date: "2026-11-04", value: 9 },
    ];
    expect(peak(data)).toEqual({ date: "2026-11-03", value: 9 });
    expect(peak([{ date: "2026-11-01", value: null }])).toBeNull();
  });
});
