import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import App from "./App";
import { countryKpis, problem, STORES, storeKpis } from "./test/handlers";
import { server } from "./test/server";
import { createWrapper } from "./test/wrapper";

// Default fixtures (see test/handlers.ts): last_business_date 2026-11-30, so the default range is
// 2026-11-03..2026-11-30. Odd days of the month have activity, even days have has_data false.

function renderApp() {
  return render(<App />, { wrapper: createWrapper() });
}

function recordDailyRequests() {
  const urls: URL[] = [];
  server.use(
    http.get("*/v1/kpis/daily", ({ request }) => {
      const url = new URL(request.url);
      urls.push(url);
      const { searchParams: q } = url;
      return HttpResponse.json(countryKpis(q.get("country")!, q.get("from")!, q.get("to")!));
    }),
  );
  return urls;
}

async function pickStore(user: ReturnType<typeof userEvent.setup>, code: string) {
  const select = await screen.findByRole("combobox", { name: "Store" });
  await within(select).findByRole("option", { name: new RegExp(code) });
  await user.selectOptions(select, code);
}

describe("freshness", () => {
  it("shows a loading state, then the last business date and the load time", async () => {
    renderApp();
    expect(screen.getByRole("status", { name: "Loading data freshness" })).toBeInTheDocument();
    const badge = await screen.findByRole("region", { name: "Data freshness" });
    expect(within(badge).getByText(/2026-11-30/)).toBeInTheDocument();
    expect(within(badge).getByText(/2026-12-01 06:00 UTC/)).toBeInTheDocument();
  });

  it("shows the problem and lets the user retry", async () => {
    const user = userEvent.setup();
    server.use(
      http.get("*/v1/meta/freshness", () => problem(500, "Internal Server Error", "warehouse unreachable")),
    );
    renderApp();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Internal Server Error");
    expect(alert).toHaveTextContent("warehouse unreachable");

    server.resetHandlers();
    await user.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("region", { name: "Data freshness" })).toBeInTheDocument();
  });
});

describe("filters", () => {
  it("defaults to ES and the 28 days ending at the last business date", async () => {
    renderApp();
    expect(await screen.findByLabelText("From")).toHaveValue("2026-11-03");
    expect(screen.getByLabelText("To")).toHaveValue("2026-11-30");
    expect(screen.getByLabelText("Country")).toHaveValue("ES");
    const options = within(screen.getByLabelText("Country")).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["ES", "FR", "MX", "PT", "GB"]);
  });

  it("refetches with the new range when it is valid", async () => {
    const urls = recordDailyRequests();
    renderApp();
    fireEvent.change(await screen.findByLabelText("From"), { target: { value: "2026-11-10" } });
    // The previous-period comparison is requested too, so look for the range itself, not the last call.
    await waitFor(() =>
      expect(urls.some((u) => u.searchParams.get("from") === "2026-11-10" && u.searchParams.get("to") === "2026-11-30")).toBe(true),
    );
  });

  it("rejects a range over 92 days without calling the API", async () => {
    const urls = recordDailyRequests();
    renderApp();
    await screen.findByRole("group", { name: "Sales" });
    // One request for the range, one for the previous period it is compared with.
    await waitFor(() => expect(urls).toHaveLength(2));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-01-01" } });
    expect(await screen.findByText("Range cannot exceed 92 days")).toBeInTheDocument();
    expect(urls).toHaveLength(2);
  });

  it("rejects a start date after the end date without calling the API", async () => {
    const urls = recordDailyRequests();
    renderApp();
    await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(urls).toHaveLength(2));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-12-15" } });
    expect(await screen.findByText("From must not be after To")).toBeInTheDocument();
    expect(urls).toHaveLength(2);
  });

  it("queries the other country and clears the chosen store when the country changes", async () => {
    const user = userEvent.setup();
    const urls = recordDailyRequests();
    renderApp();
    await pickStore(user, "ES-MAD-001");
    await screen.findByRole("group", { name: "Sales (EUR)" });

    await user.selectOptions(screen.getByLabelText("Country"), "GB");
    await waitFor(() => expect(urls.at(-1)?.searchParams.get("country")).toBe("GB"));
    expect(screen.getByRole("combobox", { name: "Store" })).toHaveValue("");
    expect(await screen.findByText("Select a store to see its KPIs")).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: /GB-LON-001/ })).toBeInTheDocument();
  });
});

describe("country KPIs", () => {
  it("shows the totals of the range", async () => {
    renderApp();
    const region = await screen.findByRole("region", { name: "Country KPIs" });
    expect(await within(region).findByRole("group", { name: "Sales" })).toHaveTextContent("€14,007.00");
    expect(within(region).getByRole("group", { name: "Returns" })).toHaveTextContent("€700.00");
    expect(within(region).getByRole("group", { name: "Tickets" })).toHaveTextContent("140");
    expect(within(region).getByRole("group", { name: "Units" })).toHaveTextContent("350");
  });

  it("lists every day and mutes the days without data instead of showing zeros", async () => {
    const user = userEvent.setup();
    renderApp();
    const table = await screen.findByRole("table", { name: "Daily KPIs" });
    await user.click(screen.getByRole("button", { name: "Show all 28 days" }));
    expect(within(table).getByRole("row", { name: /2026-11-03/ })).toHaveTextContent("€1,000.50");
    const empty = within(table).getByRole("row", { name: /2026-11-04/ });
    expect(empty).toHaveTextContent("No data");
    expect(empty).not.toHaveTextContent("€0.00");
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 28);
  });

  it("shows skeletons while loading", async () => {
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
    expect(await screen.findByRole("status", { name: "Loading country KPIs" })).toBeInTheDocument();
    release();
    expect(await screen.findByRole("group", { name: "Sales" })).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Loading country KPIs" })).not.toBeInTheDocument();
  });

  it("shows the problem title and detail and recovers on retry", async () => {
    const user = userEvent.setup();
    server.use(
      http.get("*/v1/kpis/daily", () => problem(503, "Service Unavailable", "warehouse unreachable")),
    );
    renderApp();
    const region = await screen.findByRole("region", { name: "Country KPIs" });
    const alert = await within(region).findByRole("alert");
    expect(alert).toHaveTextContent("Service Unavailable");
    expect(alert).toHaveTextContent("warehouse unreachable");

    server.resetHandlers();
    await user.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await within(region).findByRole("group", { name: "Sales" })).toBeInTheDocument();
  });

  it("shows an empty state when no day has data", async () => {
    server.use(
      http.get("*/v1/kpis/daily", ({ request }) => {
        const { searchParams: q } = new URL(request.url);
        const kpis = countryKpis(q.get("country")!, q.get("from")!, q.get("to")!);
        const days = kpis.days.map((d) => ({ ...d, has_data: false, tickets: 0, sales_units: 0, sales_net_eur: 0, returns_net_eur: 0 }));
        return HttpResponse.json({ ...kpis, days });
      }),
    );
    renderApp();
    const region = await screen.findByRole("region", { name: "Country KPIs" });
    expect(await within(region).findByText("No data for this period")).toBeInTheDocument();
    expect(within(region).queryByRole("group", { name: "Sales" })).not.toBeInTheDocument();
  });
});

describe("store view", () => {
  it("asks for a store before loading anything", async () => {
    renderApp();
    const region = await screen.findByRole("region", { name: "Store KPIs" });
    expect(within(region).getByText("Select a store to see its KPIs")).toBeInTheDocument();
  });

  it("shows local currency, EUR and the returns rate", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.selectOptions(await screen.findByLabelText("Country"), "GB");
    await pickStore(user, "GB-LON-001");
    const region = await screen.findByRole("region", { name: "Store KPIs" });
    expect(await within(region).findByRole("group", { name: "Sales (local)" })).toHaveTextContent("£2,800.00");
    expect(within(region).getByRole("group", { name: "Sales (EUR)" })).toHaveTextContent("€2,380.00");
    expect(within(region).getByRole("group", { name: "Returns rate" })).toHaveTextContent("10.00%");
    expect(within(region).getByText("LONDON")).toBeInTheDocument();
  });

  it("shows n/a when returns_rate is null", async () => {
    const user = userEvent.setup();
    server.use(
      http.get("*/v1/stores/:code/kpis", ({ request }) => {
        const { searchParams: q } = new URL(request.url);
        const kpis = storeKpis(STORES.stores[0]!, q.get("from")!, q.get("to")!);
        return HttpResponse.json({ ...kpis, totals: { ...kpis.totals, sales_units: 0, returns_rate: null } });
      }),
    );
    renderApp();
    await pickStore(user, "ES-MAD-001");
    const region = await screen.findByRole("region", { name: "Store KPIs" });
    expect(await within(region).findByRole("group", { name: "Returns rate" })).toHaveTextContent("n/a");
  });

  it("shows the problem when the store request fails", async () => {
    const user = userEvent.setup();
    server.use(http.get("*/v1/stores/:code/kpis", () => problem(404, "Not Found", "store does not exist")));
    renderApp();
    await pickStore(user, "ES-MAD-001");
    const region = await screen.findByRole("region", { name: "Store KPIs" });
    const alert = await within(region).findByRole("alert");
    expect(alert).toHaveTextContent("store does not exist");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("shows an empty state when the store has no data", async () => {
    const user = userEvent.setup();
    server.use(
      http.get("*/v1/stores/:code/kpis", ({ request }) => {
        const { searchParams: q } = new URL(request.url);
        const kpis = storeKpis(STORES.stores[0]!, q.get("from")!, q.get("to")!);
        return HttpResponse.json({ ...kpis, days: kpis.days.map((d) => ({ ...d, has_data: false })) });
      }),
    );
    renderApp();
    await pickStore(user, "ES-MAD-001");
    const region = await screen.findByRole("region", { name: "Store KPIs" });
    expect(await within(region).findByText("No data for this period")).toBeInTheDocument();
  });
});

describe("top products", () => {
  it("lists the products and follows the limit control", async () => {
    const user = userEvent.setup();
    renderApp();
    const region = await screen.findByRole("region", { name: "Top products" });
    expect(await within(region).findAllByRole("row")).toHaveLength(1 + 10);
    expect(within(region).getByRole("row", { name: /Model 1 / })).toHaveTextContent("CAMISAS");

    await user.selectOptions(within(region).getByRole("combobox", { name: "Limit" }), "5");
    await waitFor(() => expect(within(region).getAllByRole("row")).toHaveLength(1 + 5));
  });

  it("shows an empty state when nothing was sold", async () => {
    server.use(
      http.get("*/v1/products/top", ({ request }) => {
        const { searchParams: q } = new URL(request.url);
        return HttpResponse.json({ country: q.get("country"), from: q.get("from"), to: q.get("to"), items: [] });
      }),
    );
    renderApp();
    const region = await screen.findByRole("region", { name: "Top products" });
    expect(await within(region).findByText("No products sold in this period")).toBeInTheDocument();
  });

  it("shows the problem and retries", async () => {
    const user = userEvent.setup();
    server.use(http.get("*/v1/products/top", () => problem(500, "Internal Server Error", "boom")));
    renderApp();
    const region = await screen.findByRole("region", { name: "Top products" });
    const alert = await within(region).findByRole("alert");
    expect(alert).toHaveTextContent("boom");

    server.resetHandlers();
    await user.click(within(alert).getByRole("button", { name: "Retry" }));
    expect(await within(region).findAllByRole("row")).toHaveLength(1 + 10);
  });
});
