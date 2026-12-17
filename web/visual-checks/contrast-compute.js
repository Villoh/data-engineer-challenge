async page => {
  const AXE = "__AXE__";
  const out = [];
  for (const [w, h] of [[1440, 900], [375, 812]]) for (const scheme of ["light", "dark"]) {
    await page.setViewportSize({ width: w, height: h });
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
    await page.goto("__BASE__");
    await page.waitForSelector("text=Show all 28 days");
    await page.getByRole("button", { name: "Show all 28 days" }).click();
    await page.waitForTimeout(1200);
    await page.addScriptTag({ path: AXE });
    const res = await page.evaluate(async () => {
      const cv = document.createElement("canvas"); cv.width = cv.height = 1;
      const ctx = cv.getContext("2d", { willReadFrequently: true });
      // Flatten a list of CSS colours (bottom first) the way the browser composites them.
      const flatten = (layers) => {
        ctx.clearRect(0, 0, 1, 1);
        for (const [c, a = 1] of layers) { ctx.globalAlpha = a; ctx.fillStyle = c; ctx.fillRect(0, 0, 1, 1); }
        ctx.globalAlpha = 1;
        return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
      };
      const lum = (rgb) => { const [r, g, b] = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return +((x + 0.05) / (y + 0.05)).toFixed(2); };
      const hex = (rgb) => "#" + rgb.map((v) => v.toString(16).padStart(2, "0")).join("");
      // Background stack of an element: every ancestor's background-color, root first.
      const stack = (el) => { const l = []; for (let e = el; e; e = e.parentElement) { const bg = getComputedStyle(e).backgroundColor; if (bg && bg !== "rgba(0, 0, 0, 0)") l.unshift([bg]); } return l; };
      const rows = [];
      const add = (what, fgCss, layers, min) => { const fg = flatten([[fgCss]]); const bg = flatten(layers); const r = ratio(fg, bg); rows.push({ what, fg: hex(fg), bg: hex(bg), ratio: r, min, ok: r >= min }); };

      // A. Axis ticks: fill on the panel surface (ticks sit outside the plot, no band or series behind them).
      const tick = document.querySelector(".recharts-cartesian-axis-tick-value");
      add("axis tick label (SVG text, muted)", getComputedStyle(tick).fill, stack(tick.closest("figure")), 4.5);
      // B. Peak labels: fg on the surface, and worst cases if the label overlaps the area gradient or a hatched band.
      const label = document.querySelector(".recharts-label");
      const fill = getComputedStyle(label).fill;
      const base = stack(label.closest("figure"));
      add("peak label on surface", fill, base, 4.5);
      const stop = document.querySelector("linearGradient stop");
      const sc = getComputedStyle(stop);
      add("peak label over area gradient (top stop)", fill, [...base, [sc.stopColor, +sc.stopOpacity]], 4.5);
      const pattern = document.querySelector("pattern");
      const [prect, pline] = [pattern.querySelector("rect"), pattern.querySelector("line")];
      const lc = getComputedStyle(label);
      const halo = lc.paintOrder.startsWith("stroke") && parseFloat(lc.strokeWidth) >= 3 ? [[lc.stroke]] : [];
      add(`peak label over hatched band (line pixel)${halo.length ? ", behind its surface halo" : ", no halo"}`, fill, [...base, [getComputedStyle(prect).fill], [getComputedStyle(pline).stroke, +getComputedStyle(pline).strokeOpacity], ...halo], 4.5);
      add(`peak label over area gradient${halo.length ? ", behind its surface halo" : ""}`, fill, [...base, [sc.stopColor, +sc.stopOpacity], ...halo], 4.5);
      // Graphics: the series and the peak dot on the surface, the hatch line against its own band.
      const area = document.querySelector(".recharts-area-curve");
      if (area) add("sales line (graphic)", getComputedStyle(area).stroke, base, 3);
      const bar = document.querySelector(".recharts-bar-rectangle path");
      if (bar) add("returns bar (graphic)", getComputedStyle(bar).fill, base, 3);
      // C. Table rows the sticky toolbar covered during the scan: scroll each free and ask axe again.
      const cells = [...document.querySelectorAll("table tbody tr:first-child > *")];
      cells[0].scrollIntoView({ block: "center" });
      await new Promise((r) => setTimeout(r, 200));
      const again = await axe.run({ include: cells.map((c) => [c]) }, { runOnly: ["color-contrast"] });
      const inc = again.incomplete.flatMap((p) => p.nodes).map((n) => n.any.map((a) => a.data?.messageKey || a.id).join(",") + ":" + n.target[0].split(" ").slice(-1)[0].slice(0, 40));
      rows.push({ what: `table first-row cells re-scanned unobstructed: ${again.passes.flatMap((p) => p.nodes).length} pass, ${again.violations.flatMap((p) => p.nodes).length} violations, ${inc.length} incomplete ${[...new Set(inc.map((x) => x.split(":")[0]))].join("/")}` });
      // The toolbar itself: muted label on its 92% surface over the darkest content that can scroll under it.
      const tb = document.querySelector('[role="group"][aria-label="Filters"] label');
      const tbBg = getComputedStyle(tb.closest('[role="group"]')).backgroundColor;
      const resolve = (name) => { const d = document.createElement("div"); d.style.backgroundColor = `var(${name})`; document.body.append(d); const c = getComputedStyle(d).backgroundColor; d.remove(); return c; };
      for (const under of ["--color-page", "--color-surface", "--color-fg", "--color-accent", "--color-series-2"]) {
        add(`toolbar label (muted) on surface/92 over ${under}`, getComputedStyle(tb).color, [[resolve(under)], [tbBg]], 4.5);
      }
      // Mixed backgrounds made with Tailwind opacity modifiers and the remaining token pairs on screen.
      const T = (n) => resolve(`--color-${n}`);
      const pairs = [
        ["no-data table row: muted on sunken/50 over surface", "muted", [[T("surface")], [T("sunken"), 0.5]], 4.5],
        ["hovered table row: fg on sunken/60 over surface", "fg", [[T("surface")], [T("sunken"), 0.6]], 4.5],
        ["table header: muted on sunken", "muted", [[T("sunken")]], 4.5],
        ["KPI label/hint: muted on sunken", "muted", [[T("sunken")]], 4.5],
        ["delta up (good): ok-ink on sunken", "ok-ink", [[T("sunken")]], 4.5],
        ["delta down (bad): danger on sunken", "danger", [[T("sunken")]], 4.5],
        ["country/region chip: accent-ink on accent-soft", "accent-ink", [[T("accent-soft")]], 4.5],
        ["family/currency chip: muted on sunken", "muted", [[T("sunken")]], 4.5],
        ["error box text: danger on danger-soft", "danger", [[T("danger-soft")]], 4.5],
        ["skip link / primary button: on-accent on accent", "on-accent", [[T("accent")]], 4.5],
        ["primary button hover: on-accent on accent-ink", "on-accent", [[T("accent-ink")]], 4.5],
        ["focus ring on page (graphic)", "focus", [[T("page")]], 3],
        ["focus ring on surface (graphic)", "focus", [[T("surface")]], 3],
        ["control border: border-strong on surface (graphic)", "border-strong", [[T("surface")]], 3],
        ["share bar: accent on sunken track (graphic, decorative)", "accent", [[T("sunken")]], 3],
        ["freshness dot: ok on surface (graphic, with text)", "ok", [[T("surface")]], 3],
        ["no-data hatch line: border-strong on sunken band (graphic)", "border-strong", [[T("sunken")]], 3],
      ];
      for (const [what, fg, layers, min] of pairs) add(what, T(fg), layers, min);
      return rows;
    });
    out.push(`== ${w} ${scheme}`);
    for (const r of res) out.push(r.ratio === undefined ? `  ${r.what}` : `  ${r.ok ? "OK  " : "FAIL"} ${r.what}: ${r.fg} on ${r.bg} = ${r.ratio}:1 (min ${r.min})`);
  }
  return out.join("\n");
}
