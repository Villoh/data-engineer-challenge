import html from "../index.html?raw";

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
