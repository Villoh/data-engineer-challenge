import { readFileSync } from "node:fs";
import { join } from "node:path";
import { contrast } from "./test/contrast";

// Read from disk: Vitest replaces imported CSS (even ?raw) with an empty string.
const read = (file: string) => readFileSync(join(import.meta.dirname, "styles", file), "utf8");
const tokensCss = read("tokens.css");
const css = [tokensCss, read("base.css")].join("\n");

// The full token-pair audit runs in a real browser (docs/dashboard-diseno.md); this is a cheap sanity check.
describe("theme", () => {
  it.each([
    ["light", 1],
    ["dark", 2],
  ] as const)("body text on the page and day numbers on the date-range band are readable in the %s theme", (_name, side) => {
    const colour = (token: string) =>
      new RegExp(`--color-${token}:\\s*light-dark\\(\\s*(#[0-9a-f]{6})\\s*,\\s*(#[0-9a-f]{6})\\s*\\)`, "i").exec(tokensCss)![side]!;
    expect(contrast(colour("fg"), colour("page"))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(colour("fg"), colour("accent-soft"))).toBeGreaterThanOrEqual(4.5);
  });

  it("turns animation off for users who prefer reduced motion", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*{[^@]*animation/);
  });

  it("has a forced-colours fallback", () => {
    expect(css).toMatch(/@media \(forced-colors: active\)/);
  });
});
