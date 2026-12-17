async page => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("__BASE__");
  await page.waitForSelector("text=Show all 28 days");
  await page.getByLabel("From", { exact: true }).fill("2026-10-29");
  await page.waitForSelector("text=vs previous 14 days");
  await page.waitForTimeout(800);
  const chart = page.getByRole("figure", { name: "Daily sales (EUR)" });
  await chart.getByRole("button", { name: "Show table" }).click();
  const parts = {
    header: await page.getByRole("banner").ariaSnapshot(),
    filters: await page.getByRole("group", { name: "Filters" }).ariaSnapshot(),
    "kpi-sales-card": await page.getByRole("group", { name: "Sales", exact: true }).ariaSnapshot(),
    "kpi-returns-card": await page.getByRole("group", { name: "Returns", exact: true }).ariaSnapshot(),
    "chart-with-table": await chart.ariaSnapshot(),
    "country-panel-full": await page.getByRole("region", { name: "Country KPIs" }).ariaSnapshot(),
  };
  const desc = await chart.evaluate((el) => el.getAttribute("aria-describedby").split(" ").map((id) => document.getElementById(id).textContent).join(" "));
  const provisional = await page.getByRole("group", { name: "Sales", exact: true }).getByText("Provisional").evaluate((el) => document.getElementById(el.getAttribute("aria-describedby")).textContent);
  return JSON.stringify({ parts, chartDescription: desc, provisionalDescription: provisional });
}
