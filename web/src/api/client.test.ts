import { http, HttpResponse } from "msw";
import { server } from "../test/server";
import { api, ApiError } from "./client";

const range = { from: "2026-11-01", to: "2026-11-03" };

function captureUrl(path: string) {
  let url = new URL("http://unset");
  server.use(
    http.get(path, ({ request }) => {
      url = new URL(request.url);
      return HttpResponse.json({ stores: [] });
    }),
  );
  return () => url;
}

describe("api client", () => {
  it("reads freshness", async () => {
    expect(await api.freshness()).toEqual({
      last_business_date: "2026-11-30",
      loaded_at: "2026-12-01T06:00:00Z",
    });
  });

  it("sends requests under /api/v1 with the query parameters", async () => {
    const url = captureUrl("*/v1/kpis/daily");
    await api.countryKpis({ country: "ES", ...range });
    expect(url().pathname).toBe("/api/v1/kpis/daily");
    expect(Object.fromEntries(url().searchParams)).toEqual({ country: "ES", ...range });
  });

  it("returns every day of the range and the totals", async () => {
    const kpis = await api.countryKpis({ country: "ES", ...range });
    expect(kpis.days.map((d) => d.date)).toEqual(["2026-11-01", "2026-11-02", "2026-11-03"]);
    expect(kpis.days[1]).toMatchObject({ has_data: false, tickets: 0 });
    expect(kpis.totals.tickets).toBe(20);
  });

  it("puts the store code in the path", async () => {
    const url = captureUrl("*/v1/stores/:code/kpis");
    await api.storeKpis({ storeCode: "ES-MAD-001", ...range });
    expect(url().pathname).toBe("/api/v1/stores/ES-MAD-001/kpis");
    expect(Object.fromEntries(url().searchParams)).toEqual(range);
  });

  it("keeps a null returns_rate", async () => {
    server.use(
      http.get("*/v1/stores/:code/kpis", () =>
        HttpResponse.json({
          store_code: "ES-MAD-001",
          country_code: "ES",
          currency: "EUR",
          region: "CENTRO",
          ...range,
          days: [],
          totals: {
            tickets: 0,
            sales_units: 0,
            sales_net_local: 0,
            sales_net_eur: 0,
            returns_units: 0,
            returns_net_local: 0,
            returns_rate: null,
          },
        }),
      ),
    );
    const kpis = await api.storeKpis({ storeCode: "ES-MAD-001", ...range });
    expect(kpis.totals.returns_rate).toBeNull();
  });

  it("sends the limit of top products", async () => {
    const url = captureUrl("*/v1/products/top");
    await api.topProducts({ country: "FR", ...range, limit: 3 });
    expect(Object.fromEntries(url().searchParams)).toEqual({ country: "FR", ...range, limit: "3" });
  });

  it("lists the stores of a country", async () => {
    const { stores } = await api.stores("GB");
    expect(stores.map((s) => s.store_code)).toEqual(["GB-LON-001"]);
  });

  it("turns a problem+json response into an ApiError", async () => {
    const error = await api.countryKpis({ country: "ES", from: "2026-01-01", to: "2026-12-31" }).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 400, title: "Bad Request", detail: "range exceeds 92 days" });
    expect(error.message).toContain("range exceeds 92 days");
  });

  it("reports an unknown store as 404", async () => {
    const error = await api.storeKpis({ storeCode: "XX-000", ...range }).catch((e) => e);
    expect(error).toMatchObject({ status: 404, title: "Not Found" });
  });

  it("builds a readable error when the body is not problem+json", async () => {
    server.use(http.get("*/v1/meta/freshness", () => new HttpResponse("<html>bad gateway</html>", { status: 502 })));
    const error = await api.freshness().catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(502);
    expect(error.message).not.toContain("<html>");
  });
});
