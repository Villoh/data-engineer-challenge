import { readFileSync } from "node:fs";
import { join } from "node:path";
import { contrast } from "./test/contrast";

// Read from disk: Vitest replaces imported CSS (even ?raw) with an empty string.
const css = readFileSync(join(import.meta.dirname, "index.css"), "utf8");

// The first :root block is the light theme, the second (inside prefers-color-scheme: dark) overrides it.
const blocks = [...css.matchAll(/:root\s*{([^}]*)}/g)].map((m) => m[1]!);

function tokens(block: string): Record<string, string> {
  return Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})/gi)].map((m) => [m[1]!, m[2]!]));
}

const light = tokens(blocks[0]!);
const dark = { ...light, ...tokens(blocks[1]!) };

const TEXT_AA = 4.5;
const GRAPHIC_AA = 3;

// [foreground token, background token] for text that is actually rendered in the UI.
const textPairs = [
  ["fg", "page"],
  ["fg", "surface"],
  ["muted", "page"],
  ["muted", "surface"],
  ["accent", "surface"],
  ["accent", "accent-soft"],
  ["danger", "danger-soft"],
] as const;

// Chart series and status marks must stand out from the card they sit on.
const graphicPairs = [
  ["accent", "surface"],
  ["warn", "surface"],
  ["ok", "surface"],
] as const;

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

describe("global styles", () => {
  it("draws a focus outline for keyboard users", () => {
    expect(css).toMatch(/:focus-visible\s*{[^}]*outline/);
  });

  it("turns animation off for users who prefer reduced motion", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*{[^@]*animation/);
  });
});
