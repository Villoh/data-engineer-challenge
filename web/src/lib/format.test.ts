import { conversionNote, formatChange, formatLongDate, formatMonth, formatInt, formatLoadedAt, formatMoney, formatRate } from "./format";

describe("formatMoney", () => {
  it("shows two decimals and the currency symbol", () => {
    expect(formatMoney(1000.5, "EUR")).toBe("€1,000.50");
    expect(formatMoney(2800, "GBP")).toBe("£2,800.00");
  });
});

describe("formatInt", () => {
  it("groups thousands", () => {
    expect(formatInt(1234)).toBe("1,234");
  });
});

describe("formatRate", () => {
  it("shows a percent with two decimals", () => {
    expect(formatRate(0.0812)).toBe("8.12%");
    expect(formatRate(0)).toBe("0.00%");
  });

  it("shows n/a when there are no sales to divide by", () => {
    expect(formatRate(null)).toBe("n/a");
  });
});

describe("formatLoadedAt", () => {
  it("renders the instant in UTC so it does not depend on the browser timezone", () => {
    expect(formatLoadedAt("2026-12-01T06:00:00Z")).toBe("2026-12-01 06:00 UTC");
  });
});

describe("formatChange", () => {
  it("shows a signed percent with at most one decimal", () => {
    expect(formatChange(1)).toBe("+100%");
    expect(formatChange(0.0423)).toBe("+4.2%");
    expect(formatChange(-0.031)).toBe("-3.1%");
  });

  it("shows no sign for no change", () => {
    expect(formatChange(0)).toBe("0%");
  });
});

describe("conversionNote", () => {
  it("names the local currency when it is not the target", () => {
    expect(conversionNote("EUR", ["GBP", "GBP"])).toBe("Amounts in EUR, converted from GBP at each day's rate");
  });

  it("is null when every store already sells in the target currency", () => {
    expect(conversionNote("EUR", ["EUR", "EUR"])).toBeNull();
    expect(conversionNote("EUR", [])).toBeNull();
  });

  it("lists several local currencies and leaves the target out", () => {
    expect(conversionNote("EUR", ["USD", "EUR", "GBP"])).toBe(
      "Amounts in EUR, converted from GBP and USD at each day's rate",
    );
  });
});

describe("calendar labels", () => {
  it("spell the whole date, in UTC", () => {
    expect(formatLongDate("2026-11-11")).toBe("Wednesday, 11 November 2026");
    expect(formatMonth("2026-11-01")).toBe("November 2026");
  });
});
