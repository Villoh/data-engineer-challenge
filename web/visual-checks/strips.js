async page => {
  // Frame strips on the production build. JS motion (count-up rAF, Recharts) runs on Playwright's fake
  // clock; CSS motion (reveal, fade-in, view transition) is paused and seeked with the Web Animations API.
  const BASE = "__BASE__";
  const OUT = "__OUT__";
  const TIMES = [0, 100, 250, 500, 900];
  const log = [];
  const pauseCss = () =>
    page.addStyleTag({ content: "*,*::before,*::after{animation-play-state:paused!important}" });
  const seekCss = (t) =>
    page.evaluate((t) => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = t; }), t);
  // Spin the fake clock without moving time, so timers due now (react-query notifications) run.
  const settle = async (until, arg) => {
    for (let i = 0; i < 400; i++) {
      await page.clock.runFor(0);
      if (await page.evaluate(until, arg)) return true;
      await page.waitForTimeout(25);
    }
    return false;
  };
  const kpi = () =>
    page.evaluate(() =>
      ["Sales", "Returns", "Tickets", "Units"].map((n) => {
        const g = document.querySelector(`[role=group][aria-label="${n}"]`);
        const vis = g?.querySelectorAll('[aria-hidden="true"]');
        return `${n}=${vis?.[vis.length - 1]?.textContent ?? "?"}`;
      }).join(" "),
    );

  for (const motion of ["no-preference", "reduce"]) {
    const tag = motion === "reduce" ? "-reduced" : "";
    const ctx = await page.context().browser().newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: motion, colorScheme: "light" });
    const p = await ctx.newPage();
    const prev = page;
    page = p;
    await page.clock.install({ time: new Date("2026-12-16T12:00:00Z") });
    await page.clock.pauseAt(new Date("2026-12-16T12:00:01Z"));
    await page.goto(BASE);

    // 1. Page load: reveal + count-up + charts drawing, t = 0 when the KPI cards and both charts exist.
    await pauseCss();
    await settle(() => document.querySelectorAll("[role=group][aria-label=Sales] .sr-only").length > 0 && document.querySelectorAll(".recharts-surface").length >= 3);
    for (const [i, t] of TIMES.entries()) {
      if (i) await page.clock.runFor(t - TIMES[i - 1]);
      await seekCss(t);
      await page.screenshot({ path: `${OUT}/load${tag}-t${String(t).padStart(3, "0")}.png` });
      await page.getByRole("group", { name: "Sales", exact: true }).locator("xpath=..").screenshot({ path: `${OUT}/countup${tag}-t${String(t).padStart(3, "0")}.png` });
      log.push(`${motion} load t=${t}: ${await kpi()}`);
    }

    // 2. Chart transition: change the country, t = 0 when the new charts mount.
    const before = await page.evaluate(() => document.querySelector("[role=group][aria-label=Sales] .sr-only").textContent);
    await page.getByRole("combobox", { name: "Country" }).click();
    await page.getByRole("option", { name: "FR", exact: true }).click();
    const ok = await settle((b) => {
      const sales = document.querySelector("[role=group][aria-label=Sales] .sr-only");
      return sales && sales.textContent !== b && document.querySelectorAll("figure .recharts-surface").length >= 2;
    }, before);
    log.push(`${motion} FR settled: ${ok}`);
    for (const [i, t] of TIMES.entries()) {
      if (i) await page.clock.runFor(t - TIMES[i - 1]);
      await seekCss(t);
      await page.locator("figure").first().screenshot({ path: `${OUT}/chart${tag}-t${String(t).padStart(3, "0")}.png` });
    }
    log.push(`${motion} chart after FR: ${await kpi()}`);

    // 3. Theme crossfade: Light -> Dark, t = 0 when the view transition is ready.
    await page.evaluate(() => {
      const start = document.startViewTransition?.bind(document);
      window.__vt = null;
      if (start) document.startViewTransition = (cb) => (window.__vt = start(cb));
    });
    await page.locator("label[title=Light]").click();
    await page.clock.runFor(1000);
    await page.evaluate(() => window.__vt?.finished);
    await page.evaluate(() => { window.__vt = null; });
    await page.locator("label[title=Dark]").click();
    const used = await page.evaluate(async () => { if (!window.__vt) return false; await window.__vt.ready; return true; });
    log.push(`${motion} theme switch used a view transition: ${used}`);
    for (const t of TIMES) {
      await page.evaluate((t) => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = t; }), t);
      await page.screenshot({ path: `${OUT}/theme${tag}-t${String(t).padStart(3, "0")}.png`, clip: { x: 0, y: 0, width: 1440, height: 520 } });
    }
    await page.evaluate(() => document.getAnimations().forEach((a) => a.finish()));
    await ctx.close();
    page = prev;
  }
  return log.join("\n");
}
