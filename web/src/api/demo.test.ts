import { readFileSync } from "node:fs";
import { ApiError } from "./client";
import { createDemo, type DemoData } from "./demo";
import golden from "./demo.golden.json";

const data: DemoData = JSON.parse(readFileSync("demo-data/snapshot.json", "utf8"));
const get = createDemo(data);

// demo.golden.json holds what the Python KpiService answered for the same dump (scripts/export_demo_snapshot.py).
describe("static demo", () => {
  it.each(golden.map((c) => [`${c.path} ${JSON.stringify(c.query)}`, c] as const))("answers like the API: %s", (_, c) => {
    expect(JSON.parse(JSON.stringify(get(c.path, c.query as Record<string, string | number>)))).toEqual(c.body);
  });

  it("lists the stores of a country and serves the freshness marker", () => {
    const { stores } = get("/v1/stores", { country: "ES" }) as { stores: { country_code: string }[] };
    expect(stores.length).toBeGreaterThan(0);
    expect(stores.every((s) => s.country_code === "ES")).toBe(true);
    expect(get("/v1/meta/freshness")).toEqual(data.freshness);
  });

  it.each([
    ["from after to", "/v1/kpis/daily", { country: "ES", from: "2026-02-01", to: "2026-01-01" }, 400],
    ["range over 92 days", "/v1/kpis/daily", { country: "ES", from: "2026-01-01", to: "2026-04-03" }, 400],
    ["unknown country", "/v1/kpis/daily", { country: "XX", from: "2026-01-01", to: "2026-01-02" }, 400],
    ["limit out of range", "/v1/products/top", { country: "ES", from: "2026-01-01", to: "2026-01-02", limit: 51 }, 400],
    ["unknown store", "/v1/stores/NOPE/kpis", { from: "2026-01-01", to: "2026-01-02" }, 404],
  ])("fails like the API: %s", (_, path, query, status) => {
    expect(() => get(path, query)).toThrow(expect.objectContaining({ status }) as ApiError);
  });
});
