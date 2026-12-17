import { readFileSync } from "node:fs";
import { join } from "node:path";
import { contrast } from "./test/contrast";

// Read from disk: Vitest replaces imported CSS (even ?raw) with an empty string.
const read = (file: string) => readFileSync(join(import.meta.dirname, "styles", file), "utf8");
const tokensCss = read("tokens.css");
const css = [tokensCss, read("base.css")].join("\n");

// Every colour token is defined once as light-dark(<light>, <dark>), so both themes live in one place.
const colours = [...tokensCss.matchAll(/--color-([\w-]+):\s*light-dark\(\s*(#[0-9a-f]{6})\s*,\s*(#[0-9a-f]{6})\s*\)/gi)];
const light = Object.fromEntries(colours.map((m) => [m[1]!, m[2]!]));
const dark = Object.fromEntries(colours.map((m) => [m[1]!, m[3]!]));

const TEXT_AA = 4.5;
const GRAPHIC_AA = 3;

// [foreground token, background token] for text that is actually rendered in the UI.
const textPairs = [
  ["fg", "page"],
  ["fg", "surface"],
  ["fg", "sunken"],
  ["muted", "page"],
  ["muted", "surface"],
  ["muted", "sunken"],
  ["accent-ink", "surface"],
  ["accent-ink", "accent-soft"],
  ["on-accent", "accent"],
  ["danger", "danger-soft"],
  ["danger", "surface"],
  ["ok-ink", "ok-soft"],
  // Period-over-period deltas on the KPI cards.
  ["ok-ink", "sunken"],
  ["danger", "sunken"],
  // The headline KPI card is tinted with accent-soft at its top-left corner, where its text sits.
  ["fg", "accent-soft"],
  ["muted", "accent-soft"],
  ["ok-ink", "accent-soft"],
  ["danger", "accent-soft"],
] as const;

// Chart series, status marks, control borders and the focus ring must stand out (WCAG 1.4.11).
const graphicPairs = [
  ["accent", "surface"],
  ["series-2", "surface"],
  ["ok", "surface"],
  ["border-strong", "surface"],
  ["border-strong", "page"],
  // Hatch lines of the no-data band, against the band itself.
  ["border-strong", "sunken"],
  ["focus", "page"],
  ["focus", "surface"],
  ["focus", "sunken"],
  // Metric icon chips: the icon against its tinted chip.
  ["accent-ink", "accent-soft"],
  ["series-2", "series-2-soft"],
] as const;

describe("design tokens", () => {
  it("define every colour for both themes", () => {
    const used = [...textPairs, ...graphicPairs].flat();
    for (const token of used) {
      expect(light[token], `--color-${token} light`).toBeDefined();
      expect(dark[token], `--color-${token} dark`).toBeDefined();
    }
  });

  it("define the spacing, radius, elevation, type and motion scales", () => {
    for (const token of ["--spacing", "--radius-lg", "--shadow-card", "--text-display", "--duration-base", "--ease-out"]) {
      expect(tokensCss).toContain(`${token}:`);
    }
  });
});

describe.each([
  ["light", light],
  ["dark", dark],
])("%s theme contrast", (_name, theme) => {
  it.each(textPairs)("text %s on %s is at least 4.5:1", (fg, bg) => {
    expect(contrast(theme[fg]!, theme[bg]!)).toBeGreaterThanOrEqual(TEXT_AA);
  });

  it.each(graphicPairs)("graphic %s on %s is at least 3:1", (fg, bg) => {
    expect(contrast(theme[fg]!, theme[bg]!)).toBeGreaterThanOrEqual(GRAPHIC_AA);
  });
});

describe("theme selection", () => {
  it("follows the system by default and lets data-theme force either theme", () => {
    expect(css).toMatch(/:root\s*{[^}]*color-scheme:\s*light dark/);
    expect(css).toMatch(/\[data-theme="light"\]\s*{[^}]*color-scheme:\s*light/);
    expect(css).toMatch(/\[data-theme="dark"\]\s*{[^}]*color-scheme:\s*dark/);
  });
});

describe("global styles", () => {
  it("draws a focus outline for keyboard users", () => {
    expect(css).toMatch(/:focus-visible\s*{[^}]*outline/);
  });

  it("turns animation off for users who prefer reduced motion", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*{[^@]*animation/);
  });

  it("uses tabular numerals for figures", () => {
    expect(css).toMatch(/font-variant-numeric:\s*tabular-nums/);
  });

  it("loads no font from a CDN", () => {
    expect(css).not.toMatch(/fonts\.googleapis|fonts\.gstatic|https?:\/\//);
  });
});
