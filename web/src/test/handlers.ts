import { http, HttpResponse } from "msw";
import type { components } from "../api/schema";
import type { StoreList } from "../api/stores";

type Schemas = components["schemas"];

export const FRESHNESS = { last_business_date: "2026-11-30", loaded_at: "2026-12-01T06:00:00Z" };

export const STORES: StoreList = {
  stores: [
    { store_code: "ES-MAD-001", country_code: "ES", currency: "EUR", region: "CENTRO" },
    { store_code: "GB-LON-001", country_code: "GB", currency: "GBP", region: "LONDON" },
  ],
};

const COUNTRIES = ["ES", "FR", "MX", "PT", "GB"];
const MAX_DAYS = 92;

export function problem(status: number, title: string, detail?: string) {
  return HttpResponse.json(
    { type: "about:blank", title, status, detail },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );
}

function datesBetween(from: string, to: string): string[] {
  const dates: string[] = [];
  const end = Date.parse(to);
  for (let t = Date.parse(from); t <= end; t += 86_400_000) {
    dates.push(new Date(t).toISOString().slice(0, 10));
  }
  return dates;
}

// Returns a 400 response when the shared query rules of the contract are broken.
function badRange(params: URLSearchParams) {
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const date = /^\d{4}-\d{2}-\d{2}$/;
  if (!date.test(from) || !date.test(to)) return problem(400, "Bad Request", "from/to must be YYYY-MM-DD");
  if (from > to) return problem(400, "Bad Request", "from must not be after to");
  if (datesBetween(from, to).length > MAX_DAYS) return problem(400, "Bad Request", "range exceeds 92 days");
  return null;
}

// Every day with an odd day-of-month has activity; the others are empty (has_data false, zeros).
const hasData = (date: string) => Number(date.slice(8)) % 2 === 1;

export function countryKpis(country: string, from: string, to: string): Schemas["CountryDailyKpis"] {
  const days = datesBetween(from, to).map((date): Schemas["CountryDay"] => {
    const active = hasData(date);
    return {
      date,
      has_data: active,
      tickets: active ? 10 : 0,
      sales_units: active ? 25 : 0,
      sales_net_eur: active ? 1000.5 : 0,
      returns_net_eur: active ? 50 : 0,
    };
  });
  const sum = (pick: (d: Schemas["CountryDay"]) => number) => days.reduce((acc, d) => acc + pick(d), 0);
  return {
    country,
    currency: "EUR",
    from,
    to,
    days,
    totals: {
      tickets: sum((d) => d.tickets),
      sales_units: sum((d) => d.sales_units),
      sales_net_eur: sum((d) => d.sales_net_eur),
      returns_net_eur: sum((d) => d.returns_net_eur),
    },
  };
}

export function storeKpis(store: StoreList["stores"][number], from: string, to: string): Schemas["StoreKpis"] {
  const days = datesBetween(from, to).map((date): Schemas["StoreDay"] => {
    const active = hasData(date);
    return {
      date,
      has_data: active,
      tickets: active ? 4 : 0,
      sales_units: active ? 10 : 0,
      sales_net_local: active ? 200 : 0,
      sales_net_eur: active ? 170 : 0,
      returns_units: active ? 1 : 0,
      returns_net_local: active ? 20 : 0,
    };
  });
  const sum = (pick: (d: Schemas["StoreDay"]) => number) => days.reduce((acc, d) => acc + pick(d), 0);
  const salesUnits = sum((d) => d.sales_units);
  const returnsUnits = sum((d) => d.returns_units);
  return {
    store_code: store.store_code,
    country_code: store.country_code,
    currency: store.currency,
    region: store.region,
    from,
    to,
    days,
    totals: {
      tickets: sum((d) => d.tickets),
      sales_units: salesUnits,
      sales_net_local: sum((d) => d.sales_net_local),
      sales_net_eur: sum((d) => d.sales_net_eur),
      returns_units: returnsUnits,
      returns_net_local: sum((d) => d.returns_net_local),
      returns_rate: salesUnits === 0 ? null : Number((returnsUnits / salesUnits).toFixed(4)),
    },
  };
}

const PRODUCTS: Schemas["TopProducts"]["items"] = Array.from({ length: 50 }, (_, i) => ({
  rank: i + 1,
  model_code: `MOD-${String(i + 1).padStart(3, "0")}`,
  model_name: `Model ${i + 1}`,
  family: i % 2 === 0 ? "CAMISAS" : "ABRIGOS",
  units: 500 - i,
  sales_net_eur: 10_000 - i * 100,
}));

// Implements the contract of contracts/serving-api.yaml (plus the extra GET /v1/stores).
export const handlers = [
  http.get("*/v1/meta/freshness", () => HttpResponse.json(FRESHNESS)),

  http.get("*/v1/stores", ({ request }) => {
    const country = new URL(request.url).searchParams.get("country");
    return HttpResponse.json({ stores: STORES.stores.filter((s) => !country || s.country_code === country) });
  }),

  http.get("*/v1/kpis/daily", ({ request }) => {
    const params = new URL(request.url).searchParams;
    const country = params.get("country") ?? "";
    if (!COUNTRIES.includes(country)) return problem(400, "Bad Request", `unknown country ${country}`);
    return badRange(params) ?? HttpResponse.json(countryKpis(country, params.get("from")!, params.get("to")!));
  }),

  http.get("*/v1/stores/:storeCode/kpis", ({ request, params }) => {
    const store = STORES.stores.find((s) => s.store_code === params.storeCode);
    if (!store) return problem(404, "Not Found", `store ${String(params.storeCode)} does not exist`);
    const query = new URL(request.url).searchParams;
    return badRange(query) ?? HttpResponse.json(storeKpis(store, query.get("from")!, query.get("to")!));
  }),

  http.get("*/v1/products/top", ({ request }) => {
    const params = new URL(request.url).searchParams;
    const country = params.get("country") ?? "";
    const limit = Number(params.get("limit") ?? 10);
    if (!COUNTRIES.includes(country)) return problem(400, "Bad Request", `unknown country ${country}`);
    if (!Number.isInteger(limit) || limit < 1 || limit > 50) return problem(400, "Bad Request", "limit must be 1..50");
    const bad = badRange(params);
    if (bad) return bad;
    const body: Schemas["TopProducts"] = {
      country,
      from: params.get("from")!,
      to: params.get("to")!,
      items: PRODUCTS.slice(0, limit),
    };
    return HttpResponse.json(body);
  }),
];
