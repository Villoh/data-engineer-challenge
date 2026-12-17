import { addDays, addMonths, endOfWeek, isIsoDate, monthEnd, monthGrid, startOfWeek } from "./calendar";

describe("calendar arithmetic", () => {
  it("accepts only real YYYY-MM-DD dates", () => {
    expect(isIsoDate("2026-11-03")).toBe(true);
    expect(isIsoDate("2028-02-29")).toBe(true);
    for (const bad of ["2026-02-30", "2026-1-03", "03/11/2026", "", "2026-11-3"]) expect(isIsoDate(bad)).toBe(false);
  });

  it("moves by days across months and years", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });

  it("moves by months keeping the day when it exists, clamping when not", () => {
    expect(addMonths("2026-01-31", 1)).toBe("2026-02-28");
    expect(addMonths("2028-03-31", -1)).toBe("2028-02-29");
    expect(addMonths("2026-11-15", 12)).toBe("2027-11-15");
  });

  it("starts weeks on Monday", () => {
    // 2026-11-11 is a Wednesday.
    expect(startOfWeek("2026-11-11")).toBe("2026-11-09");
    expect(endOfWeek("2026-11-11")).toBe("2026-11-15");
  });

  it("lays out a month in Monday-first weeks with blanks outside it", () => {
    const weeks = monthGrid("2026-11-20");
    expect(weeks[0]).toEqual([null, null, null, null, null, null, "2026-11-01"]);
    expect(weeks.at(-1)).toEqual(["2026-11-30", null, null, null, null, null, null]);
    expect(weeks.flat().filter(Boolean)).toHaveLength(30);
    expect(monthEnd("2028-02-10")).toBe("2028-02-29");
  });
});
