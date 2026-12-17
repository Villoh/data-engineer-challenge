import { renderHook, waitFor } from "@testing-library/react";
import { createWrapper } from "../test/wrapper";
import { ApiError } from "./client";
import {
  useCountryKpis,
  useStoreKpis,
} from "./hooks";

const range = { from: "2026-11-01", to: "2026-11-03" };

describe("query hooks", () => {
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
});
