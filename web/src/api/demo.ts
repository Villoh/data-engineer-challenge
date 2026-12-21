// Static demo (GitHub Pages, VITE_DEMO=1): answers the /v1/* requests in the browser from one JSON dump of
// the API read model (scripts/export_demo_snapshot.py). Same rules as application/kpis/snapshot.py;
// src/api/demo.test.ts checks it against responses computed by the Python service.
import { addDays, isIsoDate } from "../lib/calendar";
import { ApiError } from "./client";
// ?url: the file is only emitted (hashed, under the build base) when this module is part of the build.
import snapshotUrl from "../../demo-data/snapshot.json?url";

const MAX_DAYS = 92;
const DEFAULT_LIMIT = 10;
const MAX_LIMIT = 50;
const COUNTRIES = ["ES", "FR", "MX", "PT", "GB"];

type Columns<K extends string> = Record<K, number[]>;

export interface DemoData {
  freshness: { last_business_date: string; loaded_at: string };
  stores: { store_code: string; country_code: string; currency: string; region: string }[];
  dates: string[];
  countries: string[];
  models: [code: string, name: string, family: string][];
  store_days: Columns<
    | "date"
    | "tickets"
    | "sales_units"
    | "sales_net_local"
    | "sales_net_eur"
    | "returns_units"
    | "returns_net_local"
    | "returns_net_eur"
  > & { store: string[] };
  model_days: Columns<"country" | "model" | "date" | "units" | "sales_net_eur">;
}

type Query = Record<string, string | number>;

// ROUND_HALF_UP like the Python Decimal quantize (ties away from zero); the epsilon absorbs float noise.
// shortcut: float sums, a half-cent tie can differ by 0.01 from Decimal; upgrade to integer micros.
const money = (value: number) => (Math.sign(value) * Math.round(Math.abs(value) * 100 + 1e-6)) / 100;

function bad(detail: string): never {
  throw new ApiError(400, "Bad Request", detail);
}

function period(query: Query): { from: string; to: string } {
  const from = String(query.from ?? ""), to = String(query.to ?? "");
  if (!isIsoDate(from) || !isIsoDate(to)) bad("from and to must be dates (YYYY-MM-DD)");
  if (from > to) bad("from must not be after to");
  if (addDays(from, MAX_DAYS - 1) < to) bad(`the range must not exceed ${MAX_DAYS} days`);
  return { from, to };
}

function country(query: Query): string {
  const value = String(query.country ?? "");
  if (!COUNTRIES.includes(value)) bad(`country must be one of ${COUNTRIES.join(", ")}`);
  return value;
}

function eachDay({ from, to }: { from: string; to: string }): string[] {
  const days: string[] = [];
  for (let day = from; day <= to; day = addDays(day, 1)) days.push(day);
  return days;
}

export function createDemo(data: DemoData) {
  const storeByCode = new Map(data.stores.map((s) => [s.store_code, s]));
  const sd = data.store_days;
  const md = data.model_days;

  // store code -> date -> row index
  const storeRows = new Map<string, Map<string, number>>();
  sd.store.forEach((code, i) => {
    const byDate = storeRows.get(code) ?? new Map<string, number>();
    byDate.set(data.dates[sd.date[i]!]!, i);
    storeRows.set(code, byDate);
  });

  function storeKpis(code: string, range: { from: string; to: string }) {
    const store = storeByCode.get(code);
    if (!store) throw new ApiError(404, "Not Found", `unknown store ${code}`);
    const rows = storeRows.get(code) ?? new Map<string, number>();
    const sum = { tickets: 0, sales_units: 0, sales_net_local: 0, sales_net_eur: 0, returns_units: 0, returns_net_local: 0 };
    const days = eachDay(range).map((date) => {
      const i = rows.get(date);
      if (i === undefined) {
        return { date, has_data: false, tickets: 0, sales_units: 0, sales_net_local: 0, sales_net_eur: 0, returns_units: 0, returns_net_local: 0 };
      }
      sum.tickets += sd.tickets[i]!;
      sum.sales_units += sd.sales_units[i]!;
      sum.sales_net_local += sd.sales_net_local[i]!;
      sum.sales_net_eur += sd.sales_net_eur[i]!;
      sum.returns_units += sd.returns_units[i]!;
      sum.returns_net_local += sd.returns_net_local[i]!;
      return {
        date,
        has_data: true,
        tickets: sd.tickets[i]!,
        sales_units: sd.sales_units[i]!,
        sales_net_local: money(sd.sales_net_local[i]!),
        sales_net_eur: money(sd.sales_net_eur[i]!),
        returns_units: sd.returns_units[i]!,
        returns_net_local: money(sd.returns_net_local[i]!),
      };
    });
    return {
      ...store,
      ...range,
      days,
      totals: {
        tickets: sum.tickets,
        sales_units: sum.sales_units,
        sales_net_local: money(sum.sales_net_local),
        sales_net_eur: money(sum.sales_net_eur),
        returns_units: sum.returns_units,
        returns_net_local: money(sum.returns_net_local),
        returns_rate: sum.sales_units ? Math.round((sum.returns_units / sum.sales_units) * 10_000) / 10_000 : null,
      },
    };
  }

  function countryKpis(code: string, range: { from: string; to: string }) {
    const perDay = new Map<string, { tickets: number; sales_units: number; sales_net_eur: number; returns_net_eur: number }>();
    for (const store of data.stores) {
      if (store.country_code !== code) continue;
      for (const [date, i] of storeRows.get(store.store_code) ?? []) {
        if (date < range.from || date > range.to) continue;
        const day = perDay.get(date) ?? { tickets: 0, sales_units: 0, sales_net_eur: 0, returns_net_eur: 0 };
        day.tickets += sd.tickets[i]!;
        day.sales_units += sd.sales_units[i]!;
        day.sales_net_eur += sd.sales_net_eur[i]!;
        day.returns_net_eur += sd.returns_net_eur[i]!;
        perDay.set(date, day);
      }
    }
    const total = { tickets: 0, sales_units: 0, sales_net_eur: 0, returns_net_eur: 0 };
    const days = eachDay(range).map((date) => {
      const day = perDay.get(date);
      if (!day) return { date, has_data: false, tickets: 0, sales_units: 0, sales_net_eur: 0, returns_net_eur: 0 };
      total.tickets += day.tickets;
      total.sales_units += day.sales_units;
      total.sales_net_eur += day.sales_net_eur;
      total.returns_net_eur += day.returns_net_eur;
      return { date, has_data: true, ...day, sales_net_eur: money(day.sales_net_eur), returns_net_eur: money(day.returns_net_eur) };
    });
    return {
      country: code,
      currency: "EUR",
      ...range,
      days,
      totals: { ...total, sales_net_eur: money(total.sales_net_eur), returns_net_eur: money(total.returns_net_eur) },
    };
  }

  function topProducts(code: string, range: { from: string; to: string }, limit: number) {
    const countryIx = data.countries.indexOf(code);
    const totals = new Map<number, { units: number; sales: number }>();
    for (let i = 0; i < md.country.length; i++) {
      if (md.country[i] !== countryIx) continue;
      const date = data.dates[md.date[i]!]!;
      if (date < range.from || date > range.to) continue;
      const total = totals.get(md.model[i]!) ?? { units: 0, sales: 0 };
      total.units += md.units[i]!;
      total.sales += md.sales_net_eur[i]!;
      totals.set(md.model[i]!, total);
    }
    const ranked = [...totals]
      .map(([model, { units, sales }]) => ({ model: data.models[model]!, units, sales: money(sales) }))
      .sort((a, b) => b.sales - a.sales || (a.model[0] < b.model[0] ? -1 : 1)) // sales descending, then model_code
      .slice(0, limit);
    return {
      country: code,
      ...range,
      items: ranked.map(({ model: [model_code, model_name, family], units, sales }, i) => ({
        rank: i + 1,
        model_code,
        model_name,
        family,
        units,
        sales_net_eur: sales,
      })),
    };
  }

  return function get(path: string, query: Query = {}): unknown {
    if (path === "/v1/meta/freshness") return data.freshness;
    if (path === "/v1/stores") {
      const wanted = query.country === undefined ? null : country(query);
      return { stores: data.stores.filter((s) => wanted === null || s.country_code === wanted) };
    }
    if (path === "/v1/kpis/daily") return countryKpis(country(query), period(query));
    if (path === "/v1/products/top") {
      const limit = Number(query.limit ?? DEFAULT_LIMIT);
      if (!Number.isInteger(limit) || limit < 1 || limit > MAX_LIMIT) bad(`limit must be between 1 and ${MAX_LIMIT}`);
      return topProducts(country(query), period(query), limit);
    }
    const store = /^\/v1\/stores\/([^/]+)\/kpis$/.exec(path);
    if (store) return storeKpis(decodeURIComponent(store[1]!), period(query));
    throw new ApiError(404, "Not Found", `no such endpoint ${path}`);
  };
}

let loaded: Promise<ReturnType<typeof createDemo>> | undefined;

export async function demoGet<T>(path: string, query: Query): Promise<T> {
  loaded ??= fetch(snapshotUrl)
    .then((response) => {
      if (!response.ok) throw new ApiError(response.status, "Demo data not available");
      return response.json() as Promise<DemoData>;
    })
    .then(createDemo)
    .catch((error) => {
      loaded = undefined; // a failed download can be retried
      throw error;
    });
  return (await loaded)(path, query) as T;
}
