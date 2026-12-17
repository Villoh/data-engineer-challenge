import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, render, renderHook, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AnimatedNumber, COUNT_UP_CHANGE_MS, COUNT_UP_FIRST_MS, useCountUp } from "./components/AnimatedNumber";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
import { useReducedMotion } from "./motion";

// matchMedia is missing in jsdom: install one whose answer the test controls.
function mockReducedMotion(initial: boolean) {
  const listeners = new Set<(e: MediaQueryListEvent) => void>();
  const query = {
    matches: initial,
    media: "(prefers-reduced-motion: reduce)",
    addEventListener: (_: string, fn: (e: MediaQueryListEvent) => void) => listeners.add(fn),
    removeEventListener: (_: string, fn: (e: MediaQueryListEvent) => void) => listeners.delete(fn),
  };
  vi.stubGlobal("matchMedia", vi.fn(() => query));
  return (reduce: boolean) => {
    query.matches = reduce;
    listeners.forEach((fn) => fn({ matches: reduce } as MediaQueryListEvent));
  };
}

const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms));

beforeEach(() => vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance", "Date"] }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

describe("useReducedMotion", () => {
  it("follows the user preference, also when it changes", () => {
    const setReduce = mockReducedMotion(false);
    const { result } = renderHook(() => useReducedMotion());
    expect(result.current).toBe(false);
    act(() => setReduce(true));
    expect(result.current).toBe(true);
  });

  it("assumes reduced motion when the browser cannot tell", () => {
    // jsdom 31 implements matchMedia, so remove it to stand for a browser without it.
    vi.stubGlobal("matchMedia", undefined);
    const { result } = renderHook(() => useReducedMotion());
    expect(result.current).toBe(true);
  });
});

describe("count-up", () => {
  it("counts up from zero once, on the first value", () => {
    mockReducedMotion(false);
    const { result } = renderHook(({ value }) => useCountUp(value), { initialProps: { value: 1000 } });
    expect(result.current).toBe(0);
    advance(COUNT_UP_FIRST_MS / 2);
    expect(result.current).toBeGreaterThan(0);
    expect(result.current).toBeLessThan(1000);
    advance(COUNT_UP_FIRST_MS);
    expect(result.current).toBe(1000);
  });

  it("does not move when a refresh brings the same value", () => {
    mockReducedMotion(false);
    const { result, rerender } = renderHook(({ value }) => useCountUp(value), { initialProps: { value: 1000 } });
    advance(COUNT_UP_FIRST_MS * 2);
    rerender({ value: 1000 });
    expect(result.current).toBe(1000);
    advance(16);
    expect(result.current).toBe(1000);
  });

  it("moves briefly from the old to the new value when it changes", () => {
    mockReducedMotion(false);
    const { result, rerender } = renderHook(({ value }) => useCountUp(value), { initialProps: { value: 1000 } });
    advance(COUNT_UP_FIRST_MS * 2);
    rerender({ value: 2000 });
    advance(COUNT_UP_CHANGE_MS / 2);
    expect(result.current).toBeGreaterThan(1000);
    expect(result.current).toBeLessThan(2000);
    advance(COUNT_UP_CHANGE_MS);
    expect(result.current).toBe(2000);
    expect(COUNT_UP_CHANGE_MS).toBeLessThan(COUNT_UP_FIRST_MS);
  });

  it("shows the value at once when the user prefers reduced motion", () => {
    mockReducedMotion(true);
    const { result, rerender } = renderHook(({ value }) => useCountUp(value), { initialProps: { value: 1000 } });
    expect(result.current).toBe(1000);
    expect(vi.getTimerCount()).toBe(0);
    rerender({ value: 2000 });
    expect(result.current).toBe(2000);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("renders the final figure synchronously under reduced motion, with nothing scheduled", () => {
    mockReducedMotion(true);
    render(
      <p data-testid="figure">
        <AnimatedNumber value={1234.5} format={(v: number) => `€${v.toFixed(2)}`} />
      </p>,
    );
    const copies = within(screen.getByTestId("figure")).getAllByText("€1234.50");
    // Both the accessible copy and the visible one already show the final value.
    expect(copies).toHaveLength(2);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("counts again only when the value changes, never on an identical refresh", () => {
    mockReducedMotion(false);
    const { result, rerender } = renderHook(({ value }) => useCountUp(value), { initialProps: { value: 1000 } });
    advance(COUNT_UP_FIRST_MS * 2);
    for (let i = 0; i < 3; i++) {
      rerender({ value: 1000 });
      expect(vi.getTimerCount()).toBe(0);
      expect(result.current).toBe(1000);
    }
    rerender({ value: 1500 });
    expect(vi.getTimerCount()).toBeGreaterThan(0);
  });

  it("never lets assistive technology hear the moving digits", () => {
    mockReducedMotion(false);
    render(
      <p data-testid="figure">
        <AnimatedNumber value={1234.5} format={(v: number) => `€${v.toFixed(2)}`} />
      </p>,
    );
    const figure = screen.getByTestId("figure");
    // The final value is in the accessible text from the first frame; the moving copy is hidden.
    expect(within(figure).getByText("€1234.50")).not.toHaveAttribute("aria-hidden");
    expect(within(figure).getByText("€0.00")).toHaveAttribute("aria-hidden", "true");
  });
});

describe("theme crossfade", () => {
  it("crossfades with a view transition when motion is allowed", async () => {
    mockReducedMotion(false);
    const startViewTransition = vi.fn((update: () => void) => update());
    Object.assign(document, { startViewTransition });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<ThemeSwitcher />);
    await user.click(screen.getByRole("radio", { name: "Dark" }));
    expect(startViewTransition).toHaveBeenCalledTimes(1);
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    Reflect.deleteProperty(document, "startViewTransition");
  });

  it("switches instantly under reduced motion", async () => {
    mockReducedMotion(true);
    const startViewTransition = vi.fn((update: () => void) => update());
    Object.assign(document, { startViewTransition });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<ThemeSwitcher />);
    await user.click(screen.getByRole("radio", { name: "Dark" }));
    expect(startViewTransition).not.toHaveBeenCalled();
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    Reflect.deleteProperty(document, "startViewTransition");
  });
});

describe("motion rules in CSS", () => {
  const css = ["tokens.css", "base.css"].map((f) => readFileSync(join(import.meta.dirname, "styles", f), "utf8")).join("\n");

  // Nothing may keep moving once the data is on screen: only the loading shimmer loops.
  it("loops only the loading shimmer", () => {
    const looping = [...css.matchAll(/([^{}]+)\{[^{}]*\binfinite\b[^{}]*\}/g)].map((m) => m[1]!.trim());
    expect(looping).toEqual([".skeleton"]);
  });

  it("reveals the page with a staggered, CSS-only animation", () => {
    expect(css).toMatch(/@keyframes reveal/);
    expect(css).toMatch(/\.reveal\s*{[^}]*animation[^}]*reveal/);
    expect(css).toMatch(/animation-delay:\s*calc\(var\(--reveal-index/);
  });
});
