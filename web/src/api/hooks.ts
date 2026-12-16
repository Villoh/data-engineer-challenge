import { useQuery } from "@tanstack/react-query";
import { api } from "./client";

type Params<K extends keyof typeof api> = Parameters<(typeof api)[K]>[0];

export const useFreshness = () => useQuery({ queryKey: ["freshness"], queryFn: api.freshness });

export const useCountryKpis = (params: Params<"countryKpis">) =>
  useQuery({ queryKey: ["countryKpis", params], queryFn: () => api.countryKpis(params) });

// storeCode is null until the user picks a store; the query stays idle meanwhile.
type StoreKpisParams = Omit<Params<"storeKpis">, "storeCode"> & { storeCode: string | null };

export const useStoreKpis = ({ storeCode, ...range }: StoreKpisParams) =>
  useQuery({
    queryKey: ["storeKpis", storeCode, range],
    queryFn: () => api.storeKpis({ storeCode: storeCode!, ...range }),
    enabled: storeCode !== null,
  });

export const useTopProducts = (params: Params<"topProducts">) =>
  useQuery({ queryKey: ["topProducts", params], queryFn: () => api.topProducts(params) });

export const useStores = (country: Params<"stores">) =>
  useQuery({ queryKey: ["stores", country], queryFn: () => api.stores(country) });
