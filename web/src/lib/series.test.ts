import { gapSeries } from "./series";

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
