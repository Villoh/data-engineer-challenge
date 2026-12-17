async page => {
  const OUT = "__OUT__";
  const out = [];
  for (const [mode, media] of [["forced-colors", { forcedColors: "active", contrast: "no-preference", colorScheme: "light" }], ["forced-colors-dark", { forcedColors: "active", contrast: "no-preference", colorScheme: "dark" }], ["contrast-more", { forcedColors: "none", contrast: "more", colorScheme: "light" }], ["contrast-more-dark", { forcedColors: "none", contrast: "more", colorScheme: "dark" }]]) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce", ...media });
    await page.goto("__BASE__");
    await page.waitForSelector("text=Show all 28 days");
    await page.getByLabel("From", { exact: true }).fill("2026-10-29");
    await page.waitForSelector("text=vs previous 14 days");
    await page.waitForTimeout(1000);
    await page.screenshot({ path: `${OUT}/${mode}.png`, fullPage: false });
    await page.getByRole("combobox", { name: "Country" }).focus();
    await page.getByRole("group", { name: "Filters" }).screenshot({ path: `${OUT}/${mode}-focus.png` });
    out.push(mode + " ok");
  }
  // Loading state under forced colors: skeletons must stay visible.
  await page.emulateMedia({ forcedColors: "active", colorScheme: "light", reducedMotion: "reduce" });
  await page.route(/\/api\/v1\/(kpis|products|stores)/, () => {});
  await page.goto("__BASE__");
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/forced-colors-loading.png` });
  await page.unrouteAll({ behavior: "ignoreErrors" });
  return out.join("\n");
}
