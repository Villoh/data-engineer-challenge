import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import App from "./App";
import { countryKpis, problem } from "./test/handlers";
import { server } from "./test/server";
import { createWrapper } from "./test/wrapper";

// Default fixtures: range 2026-11-03..2026-11-30 (28 days); the previous period is 2026-10-06..2026-11-02.
const PREVIOUS_TO = "2026-11-02";

function renderApp() {
  return render(<App />, { wrapper: createWrapper() });
}

// Answers the previous period with `previous` and every other range with the default fixtures.
function previousPeriod(previous: (kpis: ReturnType<typeof countryKpis>) => Response | object) {
  const urls: URL[] = [];
  server.use(
    http.get("*/v1/kpis/daily", ({ request }) => {
      const url = new URL(request.url);
      urls.push(url);
      const { searchParams: q } = url;
      const kpis = countryKpis(q.get("country")!, q.get("from")!, q.get("to")!);
      if (q.get("to") !== PREVIOUS_TO) return HttpResponse.json(kpis);
      const answer = previous(kpis);
      return answer instanceof Response ? answer : HttpResponse.json(answer);
    }),
  );
  return urls;
}

const halved = (kpis: ReturnType<typeof countryKpis>) => ({
  ...kpis,
  totals: Object.fromEntries(Object.entries(kpis.totals).map(([k, v]) => [k, v / 2])),
});

describe("comparison with the previous period", () => {
  it("asks the same endpoint for the period of the same length just before", async () => {
    const urls = previousPeriod(halved);
    renderApp();
    await waitFor(() =>
      expect(urls.some((u) => u.searchParams.get("from") === "2026-10-06" && u.searchParams.get("to") === PREVIOUS_TO)).toBe(true),
    );
  });

  it("shows the signed change of every total", async () => {
    previousPeriod(halved);
    renderApp();
    const region = await screen.findByRole("region", { name: "Country KPIs" });
    for (const name of ["Sales", "Returns", "Tickets", "Units"]) {
      expect(await within(region).findByRole("group", { name })).toHaveTextContent("+100% vs previous 28 days");
    }
  });

  // Screen readers read "-1.9%" as "dash 1.9 percent": the direction is spoken as a word instead.
  it("reads the direction as a word", async () => {
    previousPeriod(halved);
    renderApp();
    const sales = await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(sales).toHaveTextContent("up 100%"));
    expect(within(sales).getByText("+100%")).toHaveAttribute("aria-hidden", "true");
  });

  it("shows no comparison when the previous period has no data", async () => {
    previousPeriod((kpis) => ({
      ...kpis,
      days: kpis.days.map((d) => ({ ...d, has_data: false })),
      totals: { tickets: 0, sales_units: 0, sales_net_eur: 0, returns_net_eur: 0 },
    }));
    renderApp();
    const sales = await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(sales).toHaveTextContent("€14,007.00"));
    expect(sales).not.toHaveTextContent("vs previous");
  });

  // Real case: the history starts inside the previous period, so its totals cover fewer days.
  it("shows no comparison when the previous period has fewer days with data", async () => {
    previousPeriod((kpis) => {
      const days = kpis.days.map((d, i) => (i < 10 ? { ...d, has_data: false } : d));
      return halved({ ...kpis, days });
    });
    renderApp();
    const sales = await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(sales).toHaveTextContent("€14,007.00"));
    expect(sales).not.toHaveTextContent("vs previous");
  });

  it("leaves the totals alone when the previous period fails", async () => {
    previousPeriod(() => problem(503, "Service Unavailable", "warehouse unreachable"));
    renderApp();
    const region = await screen.findByRole("region", { name: "Country KPIs" });
    expect(await within(region).findByRole("group", { name: "Sales" })).toHaveTextContent("€14,007.00");
    expect(within(region).queryByRole("alert")).not.toBeInTheDocument();
    expect(within(region).getByRole("group", { name: "Sales" })).not.toHaveTextContent("vs previous");
  });
});

describe("provisional comparison", () => {
  it("marks the change as provisional in words while the last days are settling", async () => {
    previousPeriod(halved);
    renderApp();
    const sales = await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(sales).toHaveTextContent("+100% vs previous 28 days"));
    const mark = within(sales).getByText("Provisional");
    const note = document.getElementById(mark.getAttribute("aria-describedby") ?? "");
    expect(note).toHaveTextContent(/last days are still settling/i);
    expect(note).toBeVisible();
  });

  it("is final once the range ends before the settling days", async () => {
    previousPeriod(halved);
    renderApp();
    fireEvent.change(await screen.findByLabelText("To"), { target: { value: "2026-11-24" } });
    const sales = await screen.findByRole("group", { name: "Sales" });
    await waitFor(() => expect(sales).toHaveTextContent("+100% vs previous 22 days"));
    expect(sales).not.toHaveTextContent("Provisional");
  });
});

describe("daily table", () => {
  it("shows the first 10 days and expands to the whole range", async () => {
    const user = userEvent.setup();
    renderApp();
    const table = await screen.findByRole("table", { name: "Daily KPIs" });
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 10);

    const more = screen.getByRole("button", { name: "Show all 28 days" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(more).toHaveAttribute("aria-controls", table.id);
    await user.click(more);
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 28);

    const fewer = screen.getByRole("button", { name: "Show fewer days" });
    expect(fewer).toHaveAttribute("aria-expanded", "true");
    expect(fewer).toHaveFocus();
    await user.click(fewer);
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 10);
  });

  it("has no toggle when the range fits", async () => {
    renderApp();
    fireEvent.change(await screen.findByLabelText("From"), { target: { value: "2026-11-25" } });
    const table = await screen.findByRole("table", { name: "Daily KPIs" });
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(1 + 6));
    expect(screen.queryByRole("button", { name: /^Show (all|fewer)/ })).not.toBeInTheDocument();
  });
});

describe("filters", () => {
  it("say how long the selected period is", async () => {
    renderApp();
    const filters = await screen.findByRole("group", { name: "Filters" });
    expect(within(filters).getByText("28 days")).toBeInTheDocument();
    fireEvent.change(within(filters).getByLabelText("From"), { target: { value: "2026-11-10" } });
    expect(within(filters).getByText("21 days")).toBeInTheDocument();
  });

  it("group the stores by region", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(await screen.findByRole("combobox", { name: "Store" }));
    const listbox = await screen.findByRole("listbox", { name: "Store" });
    const region = await within(listbox).findByRole("group", { name: "CENTRO" });
    expect(within(region).getByRole("option", { name: "ES-MAD-001" })).toBeInTheDocument();
  });
});

describe("charts", () => {
  it("state the peak day of each series in words", async () => {
    renderApp();
    expect(await screen.findByRole("figure", { name: "Daily sales (EUR)" })).toHaveTextContent("Peak €1,000.50 on 03 Nov");
    expect(await screen.findByRole("figure", { name: "Daily returns (EUR)" })).toHaveTextContent("Peak €50.00 on 03 Nov");
  });
});
