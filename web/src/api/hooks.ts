import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "./client";

type Params<K extends keyof typeof api> = Parameters<(typeof api)[K]>[0];

// Polled every 30 s while the tab is visible (refetchIntervalInBackground stays at its false default)
// and checked once when the tab comes back, whatever the global window-focus setting.
export const useFreshness = () =>
  useQuery({ queryKey: ["freshness"], queryFn: api.freshness, refetchInterval: 30_000, refetchOnWindowFocus: "always" });

// When a new load lands (loaded_at changes), every other query is stale: reload them, and only then.
export function useReloadOnNewLoad(loadedAt: string | undefined) {
  const client = useQueryClient();
  const seen = useRef(loadedAt);
  useEffect(() => {
    if (loadedAt === undefined) return;
    if (seen.current !== undefined && seen.current !== loadedAt) {
      client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "freshness" });
    }
    seen.current = loadedAt;
  }, [client, loadedAt]);
}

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
