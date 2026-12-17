import { addDays, addMonths, endOfWeek, isIsoDate, monthGrid, startOfWeek } from "./calendar";

describe("calendar arithmetic", () => {
  it("accepts only real YYYY-MM-DD dates", () => {
    expect(isIsoDate("2028-02-29")).toBe(true);
    for (const bad of ["2026-02-30", "2026-1-03", "03/11/2026", ""]) expect(isIsoDate(bad)).toBe(false);
  });

  it("moves by days and months, clamping the day when the month is shorter", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addMonths("2026-01-31", 1)).toBe("2026-02-28");
    expect(addMonths("2028-03-31", -1)).toBe("2028-02-29");
  });

  it("starts weeks on Monday and lays a month out with blanks outside it", () => {
    expect(startOfWeek("2026-11-11")).toBe("2026-11-09");
    expect(endOfWeek("2026-11-11")).toBe("2026-11-15");
    const weeks = monthGrid("2026-11-20");
    expect(weeks[0]).toEqual([null, null, null, null, null, null, "2026-11-01"]);
    expect(weeks.flat().filter(Boolean)).toHaveLength(30);
  });
});
