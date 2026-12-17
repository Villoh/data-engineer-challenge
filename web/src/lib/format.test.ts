import { conversionNote, formatChange, formatInt, formatLoadedAt, formatMoney, formatRate } from "./format";

describe("format", () => {
  it("shows money with two decimals and the currency symbol, and thousands grouped", () => {
    expect(formatMoney(1000.5, "EUR")).toBe("€1,000.50");
    expect(formatMoney(2800, "GBP")).toBe("£2,800.00");
    expect(formatInt(1234)).toBe("1,234");
  });

  it("shows a rate as a percent, n/a when there are no sales to divide by", () => {
    expect(formatRate(0.0812)).toBe("8.12%");
    expect(formatRate(null)).toBe("n/a");
  });

  it("renders the load instant in UTC so it does not depend on the browser timezone", () => {
    expect(formatLoadedAt("2026-12-01T06:00:00Z")).toBe("2026-12-01 06:00 UTC");
  });

  it("shows a change as a signed percent with at most one decimal, none for no change", () => {
    expect(formatChange(1)).toBe("+100%");
    expect(formatChange(-0.031)).toBe("-3.1%");
    expect(formatChange(0)).toBe("0%");
  });

  it("names the local currencies of the conversion, leaving the target out", () => {
    expect(conversionNote("EUR", ["USD", "EUR", "GBP"])).toBe("Amounts in EUR, converted from GBP and USD at each day's rate");
    expect(conversionNote("EUR", ["EUR", "EUR"])).toBeNull();
  });
});
