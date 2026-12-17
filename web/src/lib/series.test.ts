import { change, gapSeries, peak } from "./series";

describe("gapSeries", () => {
  it("turns days without data into gaps instead of zeros", () => {
    const days = [
      { date: "2026-11-01", has_data: true, sales: 10 },
      { date: "2026-11-02", has_data: false, sales: 0 },
    ];
    expect(gapSeries(days, (d) => d.sales)).toEqual([
      { date: "2026-11-01", value: 10 },
      { date: "2026-11-02", value: null },
    ]);
  });

  it("keeps a real zero on a day with data", () => {
    const days = [{ date: "2026-11-01", has_data: true, sales: 0 }];
    expect(gapSeries(days, (d) => d.sales)).toEqual([{ date: "2026-11-01", value: 0 }]);
  });
});

describe("change", () => {
  it("is the ratio against the previous value", () => {
    expect(change(150, 100)).toBe(0.5);
    expect(change(50, 100)).toBe(-0.5);
  });

  it("is null when there is nothing to compare with", () => {
    expect(change(10, 0)).toBeNull();
  });
});

describe("peak", () => {
  it("finds the highest day and skips gaps", () => {
    const data = [
      { date: "2026-11-01", value: 5 },
      { date: "2026-11-02", value: null },
      { date: "2026-11-03", value: 9 },
      { date: "2026-11-04", value: 9 },
    ];
    expect(peak(data)).toEqual({ date: "2026-11-03", value: 9 });
  });

  it("is null when every day is a gap", () => {
    expect(peak([{ date: "2026-11-01", value: null }])).toBeNull();
  });
});
