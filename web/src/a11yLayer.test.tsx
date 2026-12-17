import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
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
