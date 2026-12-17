import { focusManager, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import App from "./App";
import { createQueryClient } from "./queryClient";
import { chooseOption } from "./test/choose";
import { countryKpis, FRESHNESS, problem } from "./test/handlers";
import { server } from "./test/server";
import { createWrapper } from "./test/wrapper";

function renderApp() {
  return render(<App />, { wrapper: createWrapper() });
}

// The production client (same defaults as main.tsx, without retries), driven by the test to simulate
// the periodic refresh without waiting 30 s.
function renderWithClient() {
  const client = createQueryClient({ retry: false });
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
  return client;
}

const announcer = () => screen.getByRole("status", { name: "Announcements" });

describe("skip link", () => {
  it("is the first tab stop and moves focus to the main content", async () => {
    const user = userEvent.setup();
    renderApp();
    await screen.findByRole("group", { name: "Sales" });
    await user.tab();
    const skip = screen.getByRole("link", { name: "Skip to content" });
    expect(skip).toHaveFocus();
    expect(skip).toHaveAttribute("href", "#main");
    await user.keyboard("{Enter}");
    expect(screen.getByRole("main")).toHaveFocus();
  });
});

describe("announcements", () => {
  it("are silent on the first load", async () => {
    renderApp();
    await screen.findByRole("group", { name: "Sales" });
    expect(announcer()).toBeEmptyDOMElement();
  });

  it("say when a panel shows new data", async () => {
    const user = userEvent.setup();
    renderApp();
    await screen.findByRole("group", { name: "Sales" });
    await chooseOption(user, "Country", "FR");
    await waitFor(() => expect(announcer()).toHaveTextContent("Country KPIs updated"));
  });

  it("say when a panel fails", async () => {
    const user = userEvent.setup();
    renderApp();
    await screen.findByRole("group", { name: "Sales" });
    server.use(http.get("*/v1/kpis/daily", () => problem(503, "Service Unavailable", "warehouse unreachable")));
    await chooseOption(user, "Country", "FR");
    await waitFor(() => expect(announcer()).toHaveTextContent("Country KPIs could not be loaded"));
  });

  it("stay silent when a refresh brings the same data", async () => {
    const client = renderWithClient();
    await screen.findByRole("group", { name: "Sales" });
    await client.refetchQueries();
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(announcer()).toBeEmptyDOMElement();
  });

  it("speak when a refresh brings different data", async () => {
    const client = renderWithClient();
    await screen.findByRole("group", { name: "Sales" });
    server.use(
      http.get("*/v1/kpis/daily", ({ request }) => {
        const { searchParams: q } = new URL(request.url);
        const kpis = countryKpis(q.get("country")!, q.get("from")!, q.get("to")!);
        return HttpResponse.json({ ...kpis, totals: { ...kpis.totals, tickets: kpis.totals.tickets + 1 } });
      }),
    );
    await client.refetchQueries();
    await waitFor(() => expect(announcer()).toHaveTextContent("Country KPIs updated"));
  });
});

describe("periodic refresh", () => {
  it("polls the freshness every 30 seconds", async () => {
    const client = renderWithClient();
    await screen.findByRole("region", { name: "Data freshness" });
    expect(client.getQueryCache().find({ queryKey: ["freshness"] })?.observers[0]?.options.refetchInterval).toBe(30_000);
  });

  // refetchIntervalInBackground defaults to false in react-query: no polling while the tab is hidden.
  it("does not poll while the tab is hidden", async () => {
    const client = renderWithClient();
    await screen.findByRole("region", { name: "Data freshness" });
    const options = client.getQueryCache().find({ queryKey: ["freshness"] })?.observers[0]?.options;
    expect(options?.refetchIntervalInBackground).not.toBe(true);
  });

  it("checks the freshness once when the tab becomes visible again", async () => {
    let calls = 0;
    server.use(
      http.get("*/v1/meta/freshness", () => {
        calls += 1;
        return HttpResponse.json(FRESHNESS);
      }),
    );
    renderWithClient();
    await screen.findByRole("region", { name: "Data freshness" });
    const before = calls;
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await waitFor(() => expect(calls).toBe(before + 1));
    focusManager.setFocused(undefined);
  });

  it("reloads the panels when a new load lands, and only then", async () => {
    const daily: string[] = [];
    server.use(
      http.get("*/v1/kpis/daily", ({ request }) => {
        const { searchParams: q } = new URL(request.url);
        daily.push(q.toString());
        return HttpResponse.json(countryKpis(q.get("country")!, q.get("from")!, q.get("to")!));
      }),
    );
    const client = renderWithClient();
    await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(client.isFetching()).toBe(0));
    const before = daily.length;

    await client.refetchQueries({ queryKey: ["freshness"] });
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(daily).toHaveLength(before);

    server.use(http.get("*/v1/meta/freshness", () => HttpResponse.json({ ...FRESHNESS, loaded_at: "2026-12-01T07:00:00Z" })));
    await client.refetchQueries({ queryKey: ["freshness"] });
    await waitFor(() => expect(daily.length).toBeGreaterThan(before));
  });
});

describe("charts", () => {
  it("describe themselves in words", async () => {
    renderApp();
    const chart = await screen.findByRole("figure", { name: "Daily sales (EUR)" });
    expect(chart).toHaveAccessibleDescription(/Peak €1,000.50 on 03 Nov/);
    expect(chart).toHaveAccessibleDescription(/14 of 28 days without data/);
  });

  it("show their data as a table on demand", async () => {
    const user = userEvent.setup();
    renderApp();
    const chart = await screen.findByRole("figure", { name: "Daily sales (EUR)" });
    const toggle = within(chart).getByRole("button", { name: "Show table" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(within(chart).queryByRole("table")).not.toBeInTheDocument();

    await user.click(toggle);
    const table = within(chart).getByRole("table", { name: "Daily sales (EUR)" });
    expect(toggle).toHaveAttribute("aria-controls", table.id);
    expect(within(chart).getByRole("button", { name: "Hide table" })).toHaveAttribute("aria-expanded", "true");
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 28);
    expect(within(table).getByRole("row", { name: /2026-11-03/ })).toHaveTextContent("€1,000.50");
    expect(within(table).getByRole("row", { name: /2026-11-04/ })).toHaveTextContent("No data");
  });
});

describe("tables", () => {
  it("are named by a caption", async () => {
    renderApp();
    for (const name of ["Daily KPIs", "Top products by sales"]) {
      const table = await screen.findByRole("table", { name });
      expect(table.querySelector("caption")).toHaveTextContent(name);
    }
  });

  it("keep the share bars of top products out of the reading order", async () => {
    renderApp();
    const table = await screen.findByRole("table", { name: "Top products by sales" });
    const row = within(table).getByRole("row", { name: /Model 1 / });
    const sales = within(row).getAllByRole("cell").at(-1)!;
    expect(sales).toHaveTextContent(/^€10,000.00$/);
    // Everything in the cell that carries no text is hidden from assistive technology.
    for (const el of sales.querySelectorAll("*")) {
      if (!el.textContent) expect(el.closest('[aria-hidden="true"]')).not.toBeNull();
    }
  });
});

describe("focus after retry", () => {
  it("moves to the panel heading once the data replaces the error", async () => {
    const user = userEvent.setup();
    server.use(http.get("*/v1/kpis/daily", () => problem(503, "Service Unavailable", "warehouse unreachable")));
    renderApp();
    const region = await screen.findByRole("region", { name: "Country KPIs" });
    const alert = await within(region).findByRole("alert");
    server.resetHandlers();
    await user.click(within(alert).getByRole("button", { name: "Retry" }));
    await within(region).findByRole("group", { name: "Sales" });
    expect(within(region).getByRole("heading", { name: "Country KPIs" })).toHaveFocus();
  });
});
