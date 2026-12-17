async page => {
  const AXE = "__AXE__";
  const ctx = page.context();
  const problem = (status, title, detail) => ({ status, contentType: "application/problem+json", body: JSON.stringify({ type: "about:blank", title, status, detail }) });
  const states = {
    loaded: { setup: async () => {}, ready: async () => {
      await page.waitForSelector("text=Show all 28 days");
      await page.getByRole("button", { name: "Show all 28 days" }).click();
      for (const b of await page.getByRole("button", { name: "Show table" }).all()) await b.click();
      const store = page.getByRole("combobox", { name: "Store" });
      await page.waitForFunction(() => document.querySelectorAll("optgroup").length > 0);
      const v = await store.evaluate((el) => el.querySelector("optgroup option").value);
      await store.selectOption(v);
      await page.waitForSelector("text=Returns rate");
      await page.getByRole("figure", { name: /Daily sales \((?!EUR)/ }).getByRole("button", { name: "Show table" }).click().catch(() => {});
      await page.waitForTimeout(1200);
    } },
    "loading-panels": { setup: () => ctx.route(/\/api\/v1\/(kpis|products|stores)/, () => {}), ready: () => page.waitForTimeout(1500) },
    "loading-freshness": { setup: () => ctx.route(/\/api\/v1\//, () => {}), ready: () => page.waitForTimeout(1500) },
    error: { setup: () => ctx.route(/\/api\/v1\/(kpis|products)/, (r) => r.fulfill(problem(503, "Service Unavailable", "warehouse unreachable"))), ready: () => page.waitForSelector("text=Retry") },
    empty: { setup: async () => {
      await ctx.route(/\/api\/v1\/kpis\/daily/, async (r) => { const res = await r.fetch(); const b = await res.json(); b.days = b.days.map((d) => ({ ...d, has_data: false })); await r.fulfill({ response: res, json: b }); });
      await ctx.route(/\/api\/v1\/products\/top/, async (r) => { const res = await r.fetch(); const b = await res.json(); await r.fulfill({ response: res, json: { ...b, items: [] } }); });
    }, ready: () => page.waitForSelector("text=No products sold in this period") },
    "no-data-yet": { setup: () => ctx.route(/\/api\/v1\/meta\/freshness/, (r) => r.fulfill(problem(503, "Read model unavailable", "nothing loaded yet"))), ready: () => page.waitForSelector("text=No data yet") },
  };
  const out = [];
  for (const [w, h] of [[1440, 900], [375, 812]]) for (const scheme of ["light", "dark"]) for (const [name, s] of Object.entries(states)) {
    await page.setViewportSize({ width: w, height: h });
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce", forcedColors: "none", contrast: "no-preference" });
    await s.setup();
    await page.goto("__BASE__");
    await s.ready();
    await page.addScriptTag({ path: AXE });
    const r = await page.evaluate(async () => {
      const res = await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"] } });
      return { v: res.violations.map((x) => `${x.id}(${x.impact}): ${x.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`), incomplete: res.incomplete.map((x) => `${x.id}:${x.nodes.length}`) };
    });
    out.push(`${w} ${scheme} ${name}: ${r.v.length} violations${r.v.length ? "\n   " + r.v.join("\n   ") : ""}  [incomplete: ${r.incomplete.join(", ") || "none"}]`);
    await ctx.unrouteAll({ behavior: "ignoreErrors" });
  }
  return out.join("\n");
}
