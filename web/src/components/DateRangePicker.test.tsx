import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { AnnouncerProvider } from "./Announcer";
import { DateRangePicker } from "./DateRangePicker";

// Fixtures: odd days of the month have data, even days do not. jsdom is 1024 px wide: two months.
const MAX = "2026-11-30";

function Harness({ initial }: { initial: { from: string; to: string } }) {
  const [range, setRange] = useState(initial);
  return (
    <AnnouncerProvider>
      <DateRangePicker range={range} onRange={setRange} max={MAX} country="ES" />
      <output data-testid="range">{`${range.from}..${range.to}`}</output>
    </AnnouncerProvider>
  );
}

function setup(from = "2026-11-11", to = "2026-11-30") {
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Harness initial={{ from, to }} />
    </QueryClientProvider>,
  );
  const startButton = screen.getByRole("button", { name: "Choose start date" });
  const endButton = screen.getByRole("button", { name: "Choose end date" });
  const range = () => screen.getByTestId("range").textContent;
  const focusedDay = () => document.activeElement?.getAttribute("aria-label");
  const months = () => within(screen.getByRole("dialog")).getAllByRole("grid").map((g) => g.getAttribute("aria-labelledby") && document.getElementById(g.getAttribute("aria-labelledby")!)?.textContent);
  return { user, startButton, endButton, range, focusedDay, months };
}

describe("DateRangePicker (APG date picker dialog, one calendar for both ends)", () => {
  it("opens the same calendar from either field, on the end being chosen", async () => {
    const { user, startButton, endButton, focusedDay, months } = setup();
    await user.click(startButton);
    expect(screen.getByRole("dialog", { name: "Choose start date" })).toHaveAttribute("aria-modal", "true");
    expect(months()).toEqual(["October 2026", "November 2026"]);
    expect(focusedDay()).toBe("Wednesday, 11 November 2026, start of range");
    expect(screen.getByRole("gridcell", { name: /^Friday, 20 November 2026, in range/ })).toHaveAttribute("aria-selected", "true");

    await user.click(endButton);
    expect(screen.getByRole("dialog", { name: "Choose end date" })).toBeInTheDocument();
    expect(focusedDay()).toMatch(/^Monday, 30 November 2026, end of range/);
  });

  it("moves by day, week, week edge, month and year with the keyboard", async () => {
    const { user, startButton, focusedDay, months } = setup();
    await user.click(startButton);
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
    expect(months()).toEqual(["November 2026", "December 2026"]);
  });

  it("picks the start, then the end, swapping an earlier one, closes, returns focus and announces", async () => {
    const { user, startButton, range } = setup();
    await user.click(startButton);
    await user.keyboard("{Enter}");
    expect(screen.getByRole("dialog", { name: "Choose end date" })).toBeInTheDocument();
    expect(within(screen.getByRole("dialog")).getByRole("status")).toHaveTextContent("Start 11 November 2026. Choose the end date.");

    await user.keyboard("{ArrowLeft}{ArrowLeft}{ArrowLeft}{Enter}");
    expect(range()).toBe("2026-11-08..2026-11-11");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(startButton).toHaveFocus();
    await waitFor(() =>
      expect(screen.getByRole("status", { name: "Announcements" })).toHaveTextContent("From 8 November 2026 to 11 November 2026, 4 days."),
    );
  });

  it("keeps Tab inside, and Escape cancels a half-picked range and returns focus", async () => {
    const { user, startButton, range } = setup();
    await user.click(startButton);
    await user.keyboard("{ArrowRight}{Enter}");
    const dialog = screen.getByRole("dialog", { name: "Choose end date" });
    for (let i = 0; i < 6; i++) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(range()).toBe("2026-11-11..2026-11-30");
    expect(startButton).toHaveFocus();
  });

  it("disables days after the latest data and says why when one is chosen", async () => {
    const { user, endButton, range, focusedDay } = setup();
    await user.click(endButton);
    await user.keyboard("{ArrowRight}");
    expect(focusedDay()).toBe("Tuesday, 1 December 2026, not loaded yet");
    expect(document.activeElement).toHaveAttribute("aria-disabled", "true");
    await user.keyboard("{Enter}");
    expect(range()).toBe("2026-11-11..2026-11-30");
    expect(within(screen.getByRole("dialog")).getByRole("status")).toHaveTextContent(
      "Tuesday, 1 December 2026 is after the latest data (Monday, 30 November 2026) and cannot be chosen.",
    );
  });

  it("marks days without data in both months and keeps them selectable", async () => {
    const { user, startButton, range } = setup();
    await user.click(startButton);
    expect(await screen.findByRole("gridcell", { name: "Sunday, 4 October 2026, no data" })).toBeInTheDocument();
    expect(screen.getByRole("gridcell", { name: "Monday, 5 October 2026" })).toBeInTheDocument();
    await user.click(screen.getByRole("gridcell", { name: "Sunday, 4 October 2026, no data" }));
    await user.click(screen.getByRole("gridcell", { name: /^Wednesday, 4 November 2026/ }));
    expect(range()).toBe("2026-10-04..2026-11-04");
  });
});
