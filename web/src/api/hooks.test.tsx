import { renderHook, waitFor } from "@testing-library/react";
import { createWrapper } from "../test/wrapper";
import { ApiError } from "./client";
import {
  useCountryKpis,
  useFreshness,
  useStoreKpis,
  useStores,
  useTopProducts,
} from "./hooks";

const range = { from: "2026-11-01", to: "2026-11-03" };

describe("query hooks", () => {
  it("useFreshness loads the freshness", async () => {
    const { result } = renderHook(() => useFreshness(), { wrapper: createWrapper() });
    expect(result.current.isPending).toBe(true);
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.last_business_date).toBe("2026-11-30");
  });

  it("useCountryKpis loads the daily KPIs", async () => {
    const { result } = renderHook(() => useCountryKpis({ country: "ES", ...range }), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.days).toHaveLength(3);
  });

  it("useCountryKpis exposes the ApiError of a rejected range", async () => {
    const { result } = renderHook(
      () => useCountryKpis({ country: "ES", from: "2026-01-01", to: "2026-12-31" }),
      { wrapper: createWrapper() },
    );
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeInstanceOf(ApiError);
    expect(result.current.error).toMatchObject({ status: 400 });
  });

  it("useStoreKpis does not fetch until a store is chosen", async () => {
    const { result, rerender } = renderHook(
      ({ storeCode }: { storeCode: string | null }) => useStoreKpis({ storeCode, ...range }),
      { wrapper: createWrapper(), initialProps: { storeCode: null } as { storeCode: string | null } },
    );
    expect(result.current.fetchStatus).toBe("idle");
    rerender({ storeCode: "ES-MAD-001" });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.store_code).toBe("ES-MAD-001");
  });

  it("useTopProducts honours the limit", async () => {
    const { result } = renderHook(() => useTopProducts({ country: "ES", ...range, limit: 5 }), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.items).toHaveLength(5);
  });

  it("useStores lists the stores of the country", async () => {
    const { result } = renderHook(() => useStores("ES"), { wrapper: createWrapper() });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.stores.map((s) => s.store_code)).toEqual(["ES-MAD-001"]);
  });
});
