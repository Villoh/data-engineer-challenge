async page => {
  // The date-range calendar: screenshots, modes, axe on the open popover and a keyboard-only pick.
  // Run with web/visual-checks/run.sh range (it fills __BASE__, __OUT__ and __AXE__).
  const BASE = "__BASE__";
  const OUT = "__OUT__";
  const log = [];
  const note = (line) => log.push(line);

  const load = async (w, h, media) => {
    await page.setViewportSize({ width: w, height: h });
    await page.emulateMedia({ reducedMotion: "reduce", forcedColors: "none", contrast: "no-preference", ...media });
    await page.goto(BASE);
    await page.waitForSelector("text=Country KPIs");
  };
  const open = async (edge) => {
    await page.getByRole("button", { name: `Choose ${edge} date` }).click();
    await page.waitForSelector('[role="gridcell"][aria-label*="no data"]', { timeout: 5000 }).catch(() => {});
  };
  const cells = () => page.getByRole("dialog").locator('[role="gridcell"]:not([aria-disabled])');
  const shot = (name) => page.screenshot({ path: `${OUT}/${name}.png` });
  const fits = async (name) => {
    const box = await page.getByRole("dialog").boundingBox();
    const vw = page.viewportSize().width;
    const grids = await page.getByRole("dialog").getByRole("grid").count();
    note(`${name}: dialog x=${Math.round(box.x)} w=${Math.round(box.width)} (viewport ${vw}), months=${grids}, inside=${box.x >= 0 && box.x + box.width <= vw}`);
  };

  // 1440, both themes: the chosen range, then a pending end previewed under the pointer.
  for (const scheme of ["light", "dark"]) {
    await load(1440, 900, { colorScheme: scheme });
    await open("start");
    await fits(`1440-${scheme}`);
    await shot(`range-1440-${scheme}`);
    await cells().nth(8).click();
    await cells().nth(30).hover();
    await shot(`range-1440-${scheme}-pending-hover`);
  }

  // 768: two months still; 375: one month in a bottom sheet with Done.
  await load(768, 1024, { colorScheme: "light" });
  await open("end");
  await fits("768-light");
  await shot("range-768-light");
  for (const scheme of ["light", "dark"]) {
    await load(375, 812, { colorScheme: scheme });
    await open("start");
    await fits(`375-${scheme}`);
    await shot(`range-375-${scheme}`);
    await cells().nth(3).click();
    await cells().nth(12).click();
    note(`375-${scheme}: after two taps dialog open=${await page.getByRole("dialog").isVisible()}, Done visible=${await page.getByRole("button", { name: "Done" }).isVisible()}`);
    await shot(`range-375-${scheme}-done`);
    await page.getByRole("button", { name: "Done" }).click();
    note(`375-${scheme}: Done -> From=${await page.getByRole("textbox", { name: "From", exact: true }).inputValue()} To=${await page.getByRole("textbox", { name: "To", exact: true }).inputValue()}`);
  }

  // Forced colours and more contrast, with a pending preview so the band, circles and ring all show.
  for (const [name, media] of [["forced-colors", { forcedColors: "active" }], ["contrast-more", { contrast: "more" }]]) {
    for (const scheme of ["light", "dark"]) {
      await load(1440, 900, { colorScheme: scheme, ...media });
      await open("start");
      await cells().nth(8).click();
      await cells().nth(30).hover();
      await shot(`range-${name}-${scheme}`);
    }
  }

  // axe on the open popover (chosen range and pending preview), both themes, desktop and phone.
  for (const [w, h] of [[1440, 900], [375, 812]]) {
    for (const scheme of ["light", "dark"]) {
      await load(w, h, { colorScheme: scheme });
      await open("start");
      await page.addScriptTag({ path: "__AXE__" });
      for (const state of ["range", "pending"]) {
        if (state === "pending") await cells().nth(8).click();
        const v = await page.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"] } })).violations.map((x) => `${x.id}(${x.impact}): ${x.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`));
        note(`axe ${w} ${scheme} ${state}: ${v.length} violations ${v.join("; ")}`);
      }
    }
  }

  // Keyboard only: Tab to the start field's calendar button, pick a range with arrows and Enter.
  await load(1440, 900, { colorScheme: "light" });
  const focused = () => page.evaluate(() => {
    const el = document.activeElement;
    return el.getAttribute("aria-label") || el.textContent.trim().slice(0, 40) || el.tagName;
  });
  for (let i = 0; i < 12 && (await focused()) !== "Choose start date"; i++) await page.keyboard.press("Tab");
  note(`kb: focus on "${await focused()}"`);
  const press = async (key) => {
    await page.keyboard.press(key);
    const heading = await page.getByRole("dialog").getByRole("heading").textContent().catch(() => "(closed)");
    const status = await page.getByRole("dialog").getByRole("status").textContent().catch(() => "");
    note(`kb: ${key.padEnd(12)} -> focus "${await focused()}" | heading "${heading}" | status "${status}"`);
  };
  for (const key of ["Enter", "PageUp", "Home", "ArrowDown", "Enter", "PageDown", "ArrowRight", "ArrowRight", "Enter"]) await press(key);
  await page.waitForTimeout(500);
  note(`kb: fields From=${await page.getByRole("textbox", { name: "From", exact: true }).inputValue()} To=${await page.getByRole("textbox", { name: "To", exact: true }).inputValue()}`);
  note(`kb: announcer "${await page.getByRole("status", { name: "Announcements" }).textContent()}"`);
  note(`kb: period chip "${await page.getByText(/^\d+ days$/).first().textContent()}"`);
  // Then the end only, from the To field, cancelled with Escape.
  for (const key of ["Tab", "Tab", "Enter", "ArrowLeft", "ArrowLeft", "Escape"]) await press(key);
  note(`kb: after Escape From=${await page.getByRole("textbox", { name: "From", exact: true }).inputValue()} To=${await page.getByRole("textbox", { name: "To", exact: true }).inputValue()}`);

  return log.join("\n");
}
