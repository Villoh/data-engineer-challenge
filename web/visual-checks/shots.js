async page => {
  // Run with web/visual-checks/run.sh (it fills __BASE__, __OUT__ and __AXE__).
  const BASE = "__BASE__";
  const OUT = "__OUT__";
  const ctx = page.context();
  const problem = (status, title, detail) => ({
    status,
    contentType: "application/problem+json",
    body: JSON.stringify({ type: "about:blank", title, status, detail }),
  });
  const ready = async () => {
    await page.waitForSelector("text=Country KPIs");
    await page.waitForSelector("[aria-busy='true']", { state: "detached", timeout: 15000 }).catch(() => {});
  };
  const pickStore = async () => {
    const store = page.getByRole("combobox", { name: "Store" });
    await page.waitForFunction(() => {
      const s = [...document.querySelectorAll("select")].find((el) => el.options[0]?.text === "Select a store");
      return s && s.options.length > 1;
    });
    const value = await store.evaluate((el) => el.options[1].value);
    await store.selectOption(value);
    await page.waitForSelector("text=Returns rate");
  };

  // Full dashboard at three widths, both themes.
  for (const [w, h] of [[1440, 900], [768, 1024], [375, 812]]) {
    for (const scheme of ["light", "dark"]) {
      await page.setViewportSize({ width: w, height: h });
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      await page.goto(BASE);
      await page.evaluate(() => localStorage.clear());
      await page.reload();
      await ready();
      await pickStore();
      await page.waitForTimeout(1200);
      await page.screenshot({ path: `${OUT}/dashboard-${w}-${scheme}.png`, fullPage: true });
    }
  }

  // States at desktop width, both themes. Routes only affect this browser, never the API.
  const states = {
    loading: async () => {
      await ctx.route(/\/api\/v1\/(kpis|products|stores)/, () => {});
    },
    "loading-freshness": async () => {
      await ctx.route(/\/api\/v1\//, () => {});
    },
    error: async () => {
      await ctx.route(/\/api\/v1\/(kpis|products)/, (r) => r.fulfill(problem(503, "Service Unavailable", "warehouse unreachable")));
    },
    empty: async () => {
      await ctx.route(/\/api\/v1\/kpis\/daily/, async (r) => {
        const res = await r.fetch();
        const body = await res.json();
        body.days = body.days.map((d) => ({ ...d, has_data: false }));
        await r.fulfill({ response: res, json: body });
      });
      await ctx.route(/\/api\/v1\/products\/top/, async (r) => {
        const res = await r.fetch();
        const body = await res.json();
        await r.fulfill({ response: res, json: { ...body, items: [] } });
      });
    },
    "no-data-yet": async () => {
      await ctx.route(/\/api\/v1\/meta\/freshness/, (r) =>
        r.fulfill(problem(503, "Read model unavailable", "nothing has been loaded into the warehouse yet")),
      );
    },
  };
  for (const [name, setup] of Object.entries(states)) {
    for (const scheme of ["light", "dark"]) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      await setup();
      await page.goto(BASE);
      await page.waitForTimeout(name === "no-data-yet" ? 1500 : 2500);
      await page.screenshot({ path: `${OUT}/state-${name}-${scheme}.png`, fullPage: true });
      await ctx.unrouteAll({ behavior: "ignoreErrors" });
    }
  }
}
