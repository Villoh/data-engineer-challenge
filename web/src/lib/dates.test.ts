import { defaultRange, previousRange, rangeDays, validateRange } from "./dates";

describe("defaultRange", () => {
  it("covers the 28 days ending at the last business date, both included", () => {
    expect(defaultRange("2026-11-30")).toEqual({ from: "2026-11-03", to: "2026-11-30" });
  });

  it("crosses month boundaries", () => {
    expect(defaultRange("2026-03-01")).toEqual({ from: "2026-02-02", to: "2026-03-01" });
  });
});

describe("validateRange", () => {
  it("accepts a valid range", () => {
    expect(validateRange({ from: "2026-11-01", to: "2026-11-30" })).toBeNull();
  });

  it("accepts a single day", () => {
    expect(validateRange({ from: "2026-11-01", to: "2026-11-01" })).toBeNull();
  });

  it("accepts exactly 92 days", () => {
    expect(validateRange({ from: "2026-09-01", to: "2026-12-01" })).toBeNull();
  });

  it("rejects 93 days", () => {
    expect(validateRange({ from: "2026-08-31", to: "2026-12-01" })).toBe("Range cannot exceed 92 days");
  });

  it("rejects from after to", () => {
    expect(validateRange({ from: "2026-11-30", to: "2026-11-01" })).toBe("From must not be after To");
  });

  it("rejects a missing date", () => {
    expect(validateRange({ from: "", to: "2026-11-01" })).toBe("Pick a start and an end date");
  });
});

describe("previousRange", () => {
  it("is the period of the same length that ends the day before", () => {
    expect(previousRange({ from: "2026-11-03", to: "2026-11-30" })).toEqual({ from: "2026-10-06", to: "2026-11-02" });
  });

  it("handles a single day and month boundaries", () => {
    expect(previousRange({ from: "2026-03-01", to: "2026-03-01" })).toEqual({ from: "2026-02-28", to: "2026-02-28" });
  });
});

describe("rangeDays", () => {
  it("counts both ends", () => {
    expect(rangeDays({ from: "2026-11-03", to: "2026-11-30" })).toBe(28);
    expect(rangeDays({ from: "2026-11-03", to: "2026-11-03" })).toBe(1);
  });
});
