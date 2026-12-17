import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { http, HttpResponse } from "msw";
import App from "./App";
import { countryKpis, problem } from "./test/handlers";
import { server } from "./test/server";
import { chooseOption } from "./test/choose";
import { createWrapper } from "./test/wrapper";

// jsdom has no layout, so axe reports colour contrast as "incomplete", never as a pass: contrast is
// pinned by theme.test.ts and checked in a real browser (docs/dashboard-diseno.md).
async function violations() {
  const results = await axe.run(document.body, { resultTypes: ["violations"] });
  return results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

const hang = () => new Promise<never>(() => {});

// Each state as the user can reach it; `ready` waits until it is on screen.
const states: Record<string, { setup?: () => void; ready: () => Promise<unknown> }> = {
  "loaded, everything open": {
    ready: async () => {
      const user = userEvent.setup();
      await screen.findByRole("group", { name: "Sales" });
      await user.click(screen.getByRole("button", { name: "Show all 28 days" }));
      for (const figure of await screen.findAllByRole("figure")) {
        await user.click(within(figure).getByRole("button", { name: "Show table" }));
      }
      await chooseOption(user, "Store", "ES-MAD-001");
      await screen.findByRole("group", { name: "Returns rate" });
    },
  },
  "country listbox open": {
    ready: async () => {
      await screen.findByRole("group", { name: "Sales" });
      await userEvent.setup().click(screen.getByRole("combobox", { name: "Country" }));
      return screen.findByRole("listbox", { name: "Country" });
    },
  },
  "store listbox open, grouped by region": {
    ready: async () => {
      await screen.findByRole("group", { name: "Sales" });
      await userEvent.setup().click(screen.getByRole("combobox", { name: "Store" }));
      return within(await screen.findByRole("listbox", { name: "Store" })).findByRole("group", { name: "CENTRO" });
    },
  },
  "date picker open": {
    ready: async () => {
      await screen.findByRole("group", { name: "Sales" });
      await userEvent.setup().click(screen.getByRole("button", { name: "Choose From date" }));
      // Wait for the month's no-data marks too.
      return screen.findByRole("gridcell", { name: "Wednesday, 4 November 2026, no data" });
    },
  },
  "loading freshness": {
    setup: () => server.use(http.get("*/v1/meta/freshness", hang)),
    ready: () => screen.findByRole("status", { name: "Loading data freshness" }),
  },
  "loading panels": {
    setup: () => server.use(http.get("*/v1/kpis/daily", hang), http.get("*/v1/products/top", hang)),
    ready: () => screen.findByRole("status", { name: "Loading country KPIs" }),
  },
  "panel errors": {
    setup: () =>
      server.use(
        http.get("*/v1/kpis/daily", () => problem(503, "Service Unavailable", "warehouse unreachable")),
        http.get("*/v1/products/top", () => problem(503, "Service Unavailable", "warehouse unreachable")),
      ),
    ready: () => screen.findAllByRole("alert"),
  },
  "empty period": {
    setup: () =>
      server.use(
        http.get("*/v1/kpis/daily", ({ request }) => {
          const { searchParams: q } = new URL(request.url);
          const kpis = countryKpis(q.get("country")!, q.get("from")!, q.get("to")!);
          return HttpResponse.json({ ...kpis, days: kpis.days.map((d) => ({ ...d, has_data: false })) });
        }),
        http.get("*/v1/products/top", ({ request }) => {
          const { searchParams: q } = new URL(request.url);
          return HttpResponse.json({ country: q.get("country"), from: q.get("from"), to: q.get("to"), items: [] });
        }),
      ),
    ready: () => screen.findByText("No products sold in this period"),
  },
  "no data yet": {
    setup: () => server.use(http.get("*/v1/meta/freshness", () => problem(503, "Read model unavailable"))),
    ready: () => screen.findByRole("heading", { name: "No data yet" }),
  },
};

describe.each(["light", "dark"])("axe, %s theme", (theme) => {
  beforeEach(() => document.documentElement.setAttribute("data-theme", theme));
  afterEach(() => document.documentElement.removeAttribute("data-theme"));

  it.each(Object.keys(states))("finds no violation: %s", async (name) => {
    const state = states[name]!;
    state.setup?.();
    render(<App />, { wrapper: createWrapper() });
    await state.ready();
    expect(await violations()).toEqual([]);
  });
});
