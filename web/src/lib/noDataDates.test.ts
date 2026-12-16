import { noDataDates } from "./series";

describe("noDataDates", () => {
  it("lists the days without data so every chart can mark them the same way", () => {
    const days = [
      { date: "2026-11-01", has_data: true },
      { date: "2026-11-02", has_data: false },
      { date: "2026-11-03", has_data: false },
    ];
    expect(noDataDates(days)).toEqual(["2026-11-02", "2026-11-03"]);
  });

  it("is empty when every day has data", () => {
    expect(noDataDates([{ date: "2026-11-01", has_data: true }])).toEqual([]);
  });
});
