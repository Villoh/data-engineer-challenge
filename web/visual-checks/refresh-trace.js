async page => {
  // 70 s with the real API on the production build: the freshness poll fires every 30 s with identical data.
  const ctx = await page.context().browser().newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: "no-preference" });
  const p = await ctx.newPage();
  const requests = [];
  p.on("request", (r) => { if (r.url().includes("/api/")) requests.push([Date.now(), new URL(r.url()).pathname]); });
  await p.addInitScript(() => {
    window.__trace = { raf: 0, animationstart: 0, transitionstart: 0, viewTransitions: 0, kpiMutations: 0 };
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => { window.__trace.raf += 1; return raf(cb); };
    document.addEventListener("animationstart", () => (window.__trace.animationstart += 1), true);
    document.addEventListener("transitionstart", () => (window.__trace.transitionstart += 1), true);
    const vt = document.startViewTransition?.bind(document);
    if (vt) document.startViewTransition = (cb) => { window.__trace.viewTransitions += 1; return vt(cb); };
  });
  await p.goto("__BASE__");
  await p.waitForSelector("text=Show all 28 days");
  await p.waitForTimeout(5000);
  // Watch the KPI figures from here on, then reset the counters: only what happens during the polls counts.
  await p.evaluate(() => {
    for (const g of document.querySelectorAll("[role=group]")) new MutationObserver((m) => (window.__trace.kpiMutations += m.length)).observe(g, { subtree: true, childList: true, characterData: true });
    Object.assign(window.__trace, { raf: 0, animationstart: 0, transitionstart: 0, viewTransitions: 0, kpiMutations: 0 });
  });
  const t0 = Date.now();
  requests.length = 0;
  const samples = [];
  for (let s = 10; s <= 70; s += 10) {
    await p.waitForTimeout(10_000);
    samples.push(`t+${s}s ${JSON.stringify(await p.evaluate(() => window.__trace))} api so far: ${requests.length}`);
  }
  const announcer = await p.getByRole("status", { name: "Announcements" }).innerText();
  await ctx.close();
  return [
    ...samples,
    `requests during the 70 s: ${requests.map(([t, path]) => `${((t - t0) / 1000).toFixed(1)}s ${path}`).join(", ") || "none"}`,
    `announcer text at the end: "${announcer}"`,
  ].join("\n");
}
