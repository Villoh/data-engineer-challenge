// Hand-typed on purpose: GET /v1/stores?country=XX is an extra endpoint that is not in
// contracts/serving-api.yaml, so there is no generated type for it.
export interface StoreSummary {
  store_code: string;
  country_code: string;
  currency: string;
  region: string;
}

export interface StoreList {
  stores: StoreSummary[];
}
