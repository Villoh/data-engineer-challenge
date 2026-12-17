import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useState } from "react";
import { countryKpis } from "../test/handlers";
import { server } from "../test/server";
import { DatePicker } from "./DatePicker";

// Fixtures: odd days of the month have data, even days do not.
const MAX = "2026-11-30";

function Harness({ initial }: { initial: string }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <DatePicker label="From" value={value} onChange={setValue} max={MAX} country="ES" />
      <output data-testid="value">{value}</output>
    </>
  );
}

function recordMonths() {
  const asked: string[] = [];
  server.use(
    http.get("*/v1/kpis/daily", ({ request }) => {
      const q = new URL(request.url).searchParams;
      asked.push(`${q.get("from")}..${q.get("to")}`);
      return HttpResponse.json(countryKpis(q.get("country")!, q.get("from")!, q.get("to")!));
    }),
  );
  return asked;
}

function setup(initial = "2026-11-11", client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={client}>
      <Harness initial={initial} />
    </QueryClientProvider>,
  );
  const button = screen.getByRole("button", { name: "Choose From date" });
  const value = () => screen.getByTestId("value").textContent;
  const focusedDay = () => document.activeElement?.getAttribute("aria-label");
  const heading = () => within(screen.getByRole("dialog")).getByRole("grid").getAttribute("aria-labelledby");
  const month = () => document.getElementById(heading()!)?.textContent;
  return { user, button, value, focusedDay, month };
}

describe("DatePicker (APG date picker dialog)", () => {
  it("keeps a labelled text field that accepts typing", () => {
    setup();
    const input = screen.getByLabelText("From");
    expect(input).toHaveValue("2026-11-11");
    expect(input).toHaveAccessibleDescription("Format YYYY-MM-DD");
    fireEvent.change(input, { target: { value: "2026-11-05" } });
    expect(screen.getByTestId("value")).toHaveTextContent("2026-11-05");
  });

  it("opens a modal dialog with focus on the selected day", async () => {
    const { user, button, focusedDay, month } = setup();
    await user.click(button);
    const dialog = screen.getByRole("dialog", { name: "Choose From date" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(month()).toBe("November 2026");
    expect(focusedDay()).toMatch(/^Wednesday, 11 November 2026/);
  });

  it("moves by day, week, week edge, month and year with the keyboard", async () => {
    const { user, button, focusedDay, month } = setup();
    await user.click(button);
    const steps: [string, RegExp][] = [
      ["{ArrowRight}", /^Thursday, 12 November 2026/],
      ["{ArrowDown}", /^Thursday, 19 November 2026/],
      ["{ArrowLeft}", /^Wednesday, 18 November 2026/],
      ["{ArrowUp}", /^Wednesday, 11 November 2026/],
      ["{Home}", /^Monday, 9 November 2026/],
      ["{End}", /^Sunday, 15 November 2026/],
      ["{PageUp}", /^Thursday, 15 October 2026/],
      ["{PageDown}", /^Sunday, 15 November 2026/],
      ["{Shift>}{PageUp}{/Shift}", /^Saturday, 15 November 2025/],
      ["{Shift>}{PageDown}{/Shift}", /^Sunday, 15 November 2026/],
    ];
    for (const [key, day] of steps) {
      await user.keyboard(key);
      expect(focusedDay()).toMatch(day);
    }
    await user.keyboard("{ArrowRight}".repeat(17));
    expect(month()).toBe("December 2026");
  });

  it("picks the focused day with Enter, closes and returns focus to the button", async () => {
    const { user, button, value } = setup();
    await user.click(button);
    await user.keyboard("{ArrowLeft}{Enter}");
    expect(value()).toBe("2026-11-10");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(button).toHaveFocus();
  });

  it("closes on Escape without changing the value and returns focus", async () => {
    const { user, button, value } = setup();
    await user.click(button);
    await user.keyboard("{ArrowLeft}{ArrowLeft}{Escape}");
    expect(value()).toBe("2026-11-11");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(button).toHaveFocus();
  });

  it("disables days after the latest data and says why when one is chosen", async () => {
    const { user, button, value, focusedDay } = setup("2026-11-30");
    await user.click(button);
    await user.keyboard("{ArrowRight}");
    expect(focusedDay()).toBe("Tuesday, 1 December 2026, not loaded yet");
    expect(document.activeElement).toHaveAttribute("aria-disabled", "true");
    await user.keyboard("{Enter}");
    expect(value()).toBe("2026-11-30");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(within(screen.getByRole("dialog")).getByRole("status")).toHaveTextContent(
      "Tuesday, 1 December 2026 is after the latest data (Monday, 30 November 2026) and cannot be chosen.",
    );
    expect(screen.getByRole("grid")).toHaveAccessibleDescription(/not loaded yet and cannot be chosen/);
  });

  it("marks days without data, keeps them selectable, and draws the grid before the lookup answers", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    server.use(
      http.get("*/v1/kpis/daily", async ({ request }) => {
        await gate;
        const q = new URL(request.url).searchParams;
        return HttpResponse.json(countryKpis(q.get("country")!, q.get("from")!, q.get("to")!));
      }),
    );
    const { user, button, value } = setup();
    await user.click(button);
    const grid = screen.getByRole("grid");
    expect(within(grid).getByRole("gridcell", { name: "Wednesday, 4 November 2026" })).toBeInTheDocument();
    release();
    const empty = await within(grid).findByRole("gridcell", { name: "Wednesday, 4 November 2026, no data" });
    expect(within(grid).getByRole("gridcell", { name: "Thursday, 5 November 2026" })).toBeInTheDocument();
    await user.click(empty);
    expect(value()).toBe("2026-11-04");
  });

  it("looks up each month once, after navigation settles, not on every key press", async () => {
    const asked = recordMonths();
    const { user, button } = setup("2026-06-15");
    await user.click(button);
    await waitFor(() => expect(asked).toEqual(["2026-06-01..2026-06-30"]));
    await user.keyboard("{ArrowRight}{ArrowRight}{ArrowDown}{Home}{End}");
    await user.keyboard("{PageUp}{PageUp}{PageUp}");
    await waitFor(() => expect(asked).toEqual(["2026-06-01..2026-06-30", "2026-03-01..2026-03-31"]));
    await new Promise((r) => setTimeout(r, 300));
    expect(asked).toHaveLength(2);
  });

  it("answers from a cached country query that covers the month, without a request", async () => {
    const asked = recordMonths();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const params = { country: "ES", from: "2026-10-15", to: "2026-11-30" };
    client.setQueryData(["countryKpis", params], countryKpis("ES", params.from, params.to));
    const { user, button } = setup("2026-11-11", client);
    await user.click(button);
    expect(await screen.findByRole("gridcell", { name: "Wednesday, 4 November 2026, no data" })).toBeInTheDocument();
    expect(asked).toEqual([]);
  });

  it("keeps focus inside the dialog with Tab and on the month buttons when clicked", async () => {
    const { user, button, month } = setup();
    await user.click(button);
    const dialog = screen.getByRole("dialog");
    for (let i = 0; i < 6; i++) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
    const previous = within(dialog).getByRole("button", { name: "Previous month" });
    await user.click(previous);
    expect(month()).toBe("October 2026");
    expect(previous).toHaveFocus();
  });

  it("marks today", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-20T12:00:00Z"));
    const { user, button } = setup();
    await user.click(button);
    const today = screen.getByRole("gridcell", { name: /^Friday, 20 November 2026, today/ });
    expect(today).toHaveAttribute("aria-current", "date");
    vi.useRealTimers();
  });
});
