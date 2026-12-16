import html from "../index.html?raw";
import { THEME_STORAGE_KEY } from "./theme";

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
    document.head.innerHTML = '<meta name="color-scheme" content="light dark" />';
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

  it("does not break the page when storage is unavailable", () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    expect(runInlineScript).not.toThrow();
    expect(root).not.toHaveAttribute("data-theme");
    getItem.mockRestore();
  });
});
