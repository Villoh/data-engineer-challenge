import { readFileSync } from "node:fs";
import { join } from "node:path";
import html from "../index.html?raw";
import { applyThemePreference, FORCED_THEMES, readThemePreference, THEME_STORAGE_KEY } from "./theme";

const page = new DOMParser().parseFromString(html, "text/html");
const meta = (name: string) => page.querySelector(`meta[name="${name}"]`)?.getAttribute("content");

describe("index.html", () => {
  it("declares the language and a title", () => {
    expect(page.documentElement.lang).toBe("en");
    expect(page.title.trim()).not.toBe("");
  });

  it("is responsive and describes itself", () => {
    expect(meta("viewport")).toContain("width=device-width");
    expect(meta("description")?.trim()).toBeTruthy();
  });

  it("lets the browser theme its own controls before the CSS loads", () => {
    expect(meta("color-scheme")).toBe("light dark");
  });

  it("has an inline favicon so no extra request is made", () => {
    expect(page.querySelector('link[rel="icon"]')?.getAttribute("href")).toMatch(/^data:image\/svg\+xml/);
  });
});

// The stored theme must be on <html> before the first paint, or a dark-theme user sees a light flash.
describe("theme before the first paint", () => {
  const first = page.head.querySelector("script");
  const runInlineScript = () => new Function(first?.textContent ?? "")();
  const root = document.documentElement;

  beforeEach(() => {
    localStorage.clear();
    root.removeAttribute("data-theme");
    document.head.innerHTML = [...page.head.querySelectorAll("meta")].map((m) => m.outerHTML).join("");
  });

  const appliedTheme = () => root.getAttribute("data-theme") ?? "system";

  // Same key and same accepted values as src/theme.ts, or the first paint and React would disagree.
  it.each(["light", "dark", "system", "", "Dark", "purple"])("decides like src/theme.ts for %j", (stored) => {
    localStorage.setItem(THEME_STORAGE_KEY, stored);
    runInlineScript();
    expect(appliedTheme()).toBe(readThemePreference());
  });

  it.each(FORCED_THEMES)("accepts every theme src/theme.ts can force: %s", (theme) => {
    localStorage.setItem(THEME_STORAGE_KEY, theme);
    runInlineScript();
    expect(appliedTheme()).toBe(theme);
  });

  it("runs an inline script in the head before any other script", () => {
    expect(first).not.toBeNull();
    expect(first?.hasAttribute("src")).toBe(false);
    expect(page.querySelectorAll("script")[0]).toBe(first);
  });

  it.each(["dark", "light"])("applies a stored %s theme to the document", (theme) => {
    localStorage.setItem(THEME_STORAGE_KEY, theme);
    runInlineScript();
    expect(root).toHaveAttribute("data-theme", theme);
    expect(document.querySelector('meta[name="color-scheme"]')).toHaveAttribute("content", theme);
  });

  it("follows the system theme when nothing valid is stored", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "purple");
    runInlineScript();
    expect(root).not.toHaveAttribute("data-theme");
    expect(document.querySelector('meta[name="color-scheme"]')).toHaveAttribute("content", "light dark");
  });

  it.each(FORCED_THEMES)("points the mobile browser bar at the stored %s theme", (theme) => {
    localStorage.setItem(THEME_STORAGE_KEY, theme);
    runInlineScript();
    expect(activeThemeColor()).toBe(pageColour[theme]);
  });

  it("keeps the browser bar on the system theme when nothing is stored", () => {
    runInlineScript();
    expect(themeColorMedia()).toEqual(systemMedia);
  });

  it("does not break the page when storage is unavailable", () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    expect(runInlineScript).not.toThrow();
    expect(root).not.toHaveAttribute("data-theme");
    getItem.mockRestore();
  });
});

// The browser bar (meta theme-color) uses the page colour of each theme, chosen by media query.
const tokens = readFileSync(join(import.meta.dirname, "styles", "tokens.css"), "utf8");
const [, lightPage, darkPage] = tokens.match(/--color-page:\s*light-dark\(\s*(#[0-9a-f]{6})\s*,\s*(#[0-9a-f]{6})\s*\)/i) ?? [];
const pageColour: Record<string, string | undefined> = { light: lightPage, dark: darkPage };
const systemMedia = { [lightPage!]: "(prefers-color-scheme: light)", [darkPage!]: "(prefers-color-scheme: dark)" };

const themeColorMetas = () => [...document.querySelectorAll('meta[name="theme-color"]')];
const themeColorMedia = () =>
  Object.fromEntries(themeColorMetas().map((m) => [m.getAttribute("content"), m.getAttribute("media")]));
// A forced theme switches its meta to media="all" and the other one off.
const activeThemeColor = () => themeColorMetas().find((m) => m.getAttribute("media") === "all")?.getAttribute("content");

describe("meta theme-color", () => {
  it("has one entry per theme with that theme's page colour", () => {
    const metas = [...page.querySelectorAll('meta[name="theme-color"]')];
    expect(Object.fromEntries(metas.map((m) => [m.getAttribute("content"), m.getAttribute("media")]))).toEqual(systemMedia);
  });

  describe("when the user picks a theme", () => {
    beforeEach(() => {
      document.head.innerHTML = [...page.head.querySelectorAll("meta")].map((m) => m.outerHTML).join("");
    });

    it.each(FORCED_THEMES)("follows %s", (theme) => {
      applyThemePreference(theme);
      expect(activeThemeColor()).toBe(pageColour[theme]);
    });

    it("goes back to the system media queries", () => {
      applyThemePreference("dark");
      applyThemePreference("system");
      expect(themeColorMedia()).toEqual(systemMedia);
    });
  });
});
