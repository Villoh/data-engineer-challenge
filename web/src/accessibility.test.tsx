import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import App from "./App";
import { countryKpis } from "./test/handlers";
import { server } from "./test/server";
import { createWrapper } from "./test/wrapper";

function renderApp() {
  return render(<App />, { wrapper: createWrapper() });
}

async function renderLoadedApp() {
  renderApp();
  await screen.findByRole("group", { name: "Sales" });
  return { daily: await screen.findByRole("table", { name: "Daily KPIs" }), top: await screen.findByRole("table", { name: "Top products by sales" }) };
}

describe("accessibility", () => {
  it("wraps the dashboard in a main landmark", async () => {
    await renderLoadedApp();
    expect(within(screen.getByRole("main")).getByRole("region", { name: "Country KPIs" })).toBeInTheDocument();
  });

  it("gives every control an accessible name", async () => {
    await renderLoadedApp();
    const controls = document.querySelectorAll("select, input, button");
    expect(controls.length).toBeGreaterThan(0);
    controls.forEach((control) => expect(control).toHaveAccessibleName());
  });

  it("scopes the column headers and gives each row a row header", async () => {
    const { daily, top } = await renderLoadedApp();
    await userEvent.setup().click(screen.getByRole("button", { name: "Show all 28 days" }));
    for (const table of [daily, top]) {
      for (const header of within(table).getAllByRole("columnheader")) {
        expect(header).toHaveAttribute("scope", "col");
      }
    }
    expect(within(daily).getAllByRole("rowheader")).toHaveLength(28);
    expect(within(daily).getByRole("rowheader", { name: "2026-11-03" })).toBeInTheDocument();
    expect(within(top).getAllByRole("rowheader")).toHaveLength(10);
  });

  it("names the charts", async () => {
    await renderLoadedApp();
    expect(await screen.findByRole("figure", { name: "Daily sales (EUR)" })).toBeInTheDocument();
    expect(await screen.findByRole("figure", { name: "Daily returns (EUR)" })).toBeInTheDocument();
  });

  it("marks loading panels as busy and announces them politely", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    server.use(
      http.get("*/v1/kpis/daily", async ({ request }) => {
        await gate;
        const { searchParams: q } = new URL(request.url);
        return HttpResponse.json(countryKpis(q.get("country")!, q.get("from")!, q.get("to")!));
      }),
    );
    renderApp();
    const loading = await screen.findByRole("status", { name: "Loading country KPIs" });
    expect(loading).toHaveAttribute("aria-busy", "true");
    expect(loading).toHaveAttribute("aria-live", "polite");
    release();
    await screen.findByRole("group", { name: "Sales" });
  });
});
