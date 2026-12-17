async page => {
  // Production build, 4x CPU throttle (CDP), real API. CLS over load + count-up; long tasks during the count-up.
  const out = [];
  const runs = [
    ["full page", "__BASE__", false, 1440, 900],
    ["full page", "__BASE__", false, 1440, 900],
    ["full page", "__BASE__", false, 375, 812],
    ["full page", "__BASE__", false, 375, 812],
  ];
  for (const [label, url, holdCharts, w, h] of runs) {
    const ctx = await page.context().browser().newContext({ viewport: { width: w, height: h }, reducedMotion: "no-preference" });
    const p = await ctx.newPage();
    const cdp = await ctx.newCDPSession(p);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    await p.addInitScript(() => {
      window.__cls = 0; window.__shifts = []; window.__long = [];
      new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) { window.__cls += e.value; window.__shifts.push([Math.round(e.startTime), +e.value.toFixed(4)]); } }).observe({ type: "layout-shift", buffered: true });
      new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__long.push([Math.round(e.startTime), Math.round(e.duration)]); }).observe({ type: "longtask", buffered: true });
      // When the first KPI figure shows a moving value, the count-up has started.
      window.__countStart = null;
      new MutationObserver(() => {
        if (window.__countStart === null && document.querySelector("[data-final]")) window.__countStart = Math.round(performance.now());
      }).observe(document, { subtree: true, childList: true, attributes: true });
    });
    if (holdCharts) await p.route(/TrendChart-.*\.js/, () => {});
    await cdp.send("Performance.enable");
    await p.goto(url);
    await p.waitForSelector("table", { timeout: 60000 });
    const m0 = Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map((m) => [m.name, m.value]));
    await p.waitForFunction(() => document.querySelectorAll("figure .recharts-surface").length >= 2, null, { timeout: 60000 });
    const chartsAt = await p.evaluate(() => Math.round(performance.now()));
    await p.waitForTimeout(3000);
    const m1 = Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map((m) => [m.name, m.value]));
    const layouts = m1.LayoutCount - m0.LayoutCount;
    const layoutMs = ((m1.LayoutDuration - m0.LayoutDuration) * 1000).toFixed(1);
    const r = await p.evaluate(() => ({ cls: +window.__cls.toFixed(4), shifts: window.__shifts, long: window.__long, start: window.__countStart }));
    const during = r.long.filter(([t, d]) => r.start !== null && t + d >= r.start && t <= r.start + 900);
    const maxDuring = Math.max(0, ...during.map(([, d]) => d));
    out.push(`[${label}] ${w}px 4x CPU: charts visible by ~${chartsAt} ms; layouts after first table paint ${layouts} totalling ${layoutMs} ms; CLS ${r.cls} (shifts ${JSON.stringify(r.shifts)}); count-up started at ${r.start} ms; long tasks during count-up window [start, start+900]: ${JSON.stringify(during)} -> max ${maxDuring} ms; all long tasks of the load: ${JSON.stringify(r.long)}`);

    // Per-frame cost of the count-up: force it again with a changed value? Measure the frame work instead:
    // style+layout time per animation frame reported by the Performance domain, sampled over the count-up.
    await ctx.close();
  }
  return out.join("\n");
}
