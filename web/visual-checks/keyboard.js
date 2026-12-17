async page => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.goto("__BASE__");
  await page.waitForSelector("text=Show all 28 days");
  await page.waitForTimeout(800);
  const describe = () => page.evaluate(() => {
    const el = document.activeElement;
    if (!el || el === document.body) return null;
    const cs = getComputedStyle(el);
    const label = el.closest("label");
    const ring = cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2
      ? `outline ${cs.outlineWidth}`
      : label && getComputedStyle(label).outlineStyle !== "none" ? "label outline"
      : el.parentElement && getComputedStyle(el.parentElement).outlineStyle !== "none" ? "field outline" : "NO RING";
    const name = el.getAttribute("aria-label") || (el.labels?.[0]?.innerText ?? "") || el.innerText || el.value;
    const r = el.getBoundingClientRect();
    return `${el.tagName.toLowerCase()}${el.type ? "[" + el.type + "]" : ""}${el.getAttribute("role") ? " role=" + el.getAttribute("role") : ""} "${name.replace(/\s+/g, " ").trim().slice(0, 50)}" ${Math.round(r.width)}x${Math.round(r.height)} ${ring}`;
  });
  const log = [];
  // Pass 1: the whole page with Tab, until focus leaves the document or loops.
  for (let i = 1; i <= 60; i++) {
    await page.keyboard.press("Tab");
    const d = await describe();
    if (!d) { log.push(`${i}. (focus left the page: back to browser chrome)`); break; }
    log.push(`${i}. ${d}`);
  }
  // Skip link: Enter moves focus to main, next Tab lands on the first filter.
  await page.goto("__BASE__");
  await page.waitForSelector("text=Show all 28 days");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  const afterSkip = await page.evaluate(() => document.activeElement?.id);
  await page.keyboard.press("Tab");
  log.push(`skip link: Enter -> #${afterSkip}; next Tab -> ${await describe()}`);
  // Shift+Tab from the last stop walks back (no trap).
  await page.keyboard.press("Shift+Tab");
  log.push(`shift+tab from first filter -> ${await describe()}`);
  // Keyboard only: change country with the keyboard, open the daily table, open a chart table.
  await page.getByRole("combobox", { name: "Country" }).focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(1500);
  log.push(`ArrowDown, ArrowDown, Enter on Country -> ${await page.getByRole("combobox", { name: "Country" }).innerText()}; announcer: "${await page.getByRole("status", { name: "Announcements" }).innerText()}"`);
  await page.getByRole("button", { name: /Show all \d+ days/ }).focus();
  await page.keyboard.press("Enter");
  log.push(`Enter on day toggle -> ${await describe()} aria-expanded=${await page.evaluate(() => document.activeElement.getAttribute("aria-expanded"))}`);
  await page.getByRole("button", { name: "Show table" }).first().focus();
  await page.keyboard.press("Space");
  log.push(`Space on chart toggle -> ${await describe()}`);
  await page.keyboard.press("Tab");
  log.push(`Tab after opening chart table -> ${await describe()}`);
  return log.join("\n");
}
