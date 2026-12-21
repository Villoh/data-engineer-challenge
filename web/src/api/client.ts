import { API_BASE_URL } from "../config";
import type { components, paths } from "./schema";
import type { StoreList } from "./stores";

type Schemas = components["schemas"];

export type Country = components["parameters"]["Country"];
export const COUNTRIES: Country[] = ["ES", "FR", "MX", "PT", "GB"];
export type CountryDailyKpis = Schemas["CountryDailyKpis"];
export type CountryDay = Schemas["CountryDay"];
export type StoreKpis = Schemas["StoreKpis"];
export type StoreDay = Schemas["StoreDay"];
export type TopProducts = Schemas["TopProducts"];
export type Freshness =
  paths["/v1/meta/freshness"]["get"]["responses"][200]["content"]["application/json"];

export interface DateRange {
  from: string;
  to: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail?: string;

  constructor(status: number, title: string, detail?: string) {
    super(detail ? `${title}: ${detail}` : title);
    this.name = "ApiError";
    this.status = status;
    this.title = title;
    this.detail = detail;
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const problem: Schemas["Problem"] = await response.json();
    return new ApiError(response.status, problem.title, problem.detail);
  } catch {
    // Not problem+json (for example an nginx 502 page): do not leak the body.
    return new ApiError(response.status, response.statusText || `HTTP ${response.status}`);
  }
}

async function get<T>(path: string, query: Record<string, string | number> = {}): Promise<T> {
  // Static build (GitHub Pages): no API, the browser answers. The constant is replaced at build time, so
  // the nginx image does not carry the demo module.
  if (import.meta.env.VITE_DEMO === "1") return (await import("./demo")).demoGet<T>(path, query);
  const url = new URL(`${API_BASE_URL}${path}`, window.location.origin);
  for (const [key, value] of Object.entries(query)) url.searchParams.set(key, String(value));
  const response = await fetch(url);
  if (!response.ok) throw await toApiError(response);
  return response.json();
}

export const api = {
  freshness: () => get<Freshness>("/v1/meta/freshness"),

  countryKpis: ({ country, from, to }: { country: Country } & DateRange) =>
    get<CountryDailyKpis>("/v1/kpis/daily", { country, from, to }),

  storeKpis: ({ storeCode, from, to }: { storeCode: string } & DateRange) =>
    get<StoreKpis>(`/v1/stores/${encodeURIComponent(storeCode)}/kpis`, { from, to }),

  topProducts: ({ country, from, to, limit }: { country: Country; limit: number } & DateRange) =>
    get<TopProducts>("/v1/products/top", { country, from, to, limit }),

  stores: (country: Country) => get<StoreList>("/v1/stores", { country }),
};
