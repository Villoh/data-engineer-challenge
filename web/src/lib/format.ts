const LOCALE = "en-GB";

export const formatMoney = (amount: number, currency: string) =>
  new Intl.NumberFormat(LOCALE, { style: "currency", currency }).format(amount);

export const formatInt = (value: number) => new Intl.NumberFormat(LOCALE).format(value);

// returns_rate is a ratio (0.0812) or null when there were no sales to divide by.
export const formatRate = (rate: number | null) => (rate === null ? "n/a" : `${(rate * 100).toFixed(2)}%`);

export const formatLoadedAt = (iso: string) => `${new Date(iso).toISOString().slice(0, 16).replace("T", " ")} UTC`;

const SHORT_DATE = new Intl.DateTimeFormat(LOCALE, { day: "2-digit", month: "short", timeZone: "UTC" });
export const formatShortDate = (date: string) => SHORT_DATE.format(new Date(date));

export const formatCompact = (value: number) =>
  new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 1 }).format(value);

const CHANGE = new Intl.NumberFormat(LOCALE, { style: "percent", maximumFractionDigits: 1, signDisplay: "exceptZero" });
export const formatChange = (ratio: number) => CHANGE.format(ratio);

// The note shown when amounts are converted: null when every store already sells in the target currency.
export function conversionNote(target: string, storeCurrencies: string[]): string | null {
  const sources = [...new Set(storeCurrencies)].filter((c) => c !== target).sort();
  if (sources.length === 0) return null;
  const list = sources.length === 1 ? sources[0] : `${sources.slice(0, -1).join(", ")} and ${sources.at(-1)}`;
  return `Amounts in ${target}, converted from ${list} at each day's rate`;
}

const LONG_DATE = new Intl.DateTimeFormat(LOCALE, { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
export const formatLongDate = (date: string) => LONG_DATE.format(new Date(date));

const DATE = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
export const formatDate = (date: string) => DATE.format(new Date(date));

const MONTH = new Intl.DateTimeFormat(LOCALE, { month: "long", year: "numeric", timeZone: "UTC" });
export const formatMonth = (date: string) => MONTH.format(new Date(date));
