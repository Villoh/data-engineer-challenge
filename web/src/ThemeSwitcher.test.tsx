import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
import { createWrapper } from "./test/wrapper";
import { THEME_STORAGE_KEY } from "./theme";

const html = document.documentElement;

beforeEach(() => {
  localStorage.clear();
  html.removeAttribute("data-theme");
});

function renderSwitcher() {
  render(<ThemeSwitcher />);
  return screen.getByRole("group", { name: "Theme" });
}

describe("theme switcher", () => {
  it("follows the system theme until the user picks one", () => {
    const group = renderSwitcher();
    expect(within(group).getByRole("radio", { name: "System" })).toBeChecked();
    expect(html).not.toHaveAttribute("data-theme");
  });

  it("applies and remembers a manual choice", async () => {
    const user = userEvent.setup();
    const group = renderSwitcher();

    await user.click(within(group).getByRole("radio", { name: "Dark" }));
    expect(html).toHaveAttribute("data-theme", "dark");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    await user.click(within(group).getByRole("radio", { name: "Light" }));
    expect(html).toHaveAttribute("data-theme", "light");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });

  it("goes back to the system theme and forgets the choice", async () => {
    const user = userEvent.setup();
    localStorage.setItem(THEME_STORAGE_KEY, "dark");
    const group = renderSwitcher();

    await user.click(within(group).getByRole("radio", { name: "System" }));
    expect(html).not.toHaveAttribute("data-theme");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
  });

  it("starts from the stored choice", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "dark");
    const group = renderSwitcher();
    expect(within(group).getByRole("radio", { name: "Dark" })).toBeChecked();
  });

  it("treats an unknown stored value as the system theme", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "purple");
    const group = renderSwitcher();
    expect(within(group).getByRole("radio", { name: "System" })).toBeChecked();
  });

  it("still switches when storage is blocked", async () => {
    const user = userEvent.setup();
    const blocked = () => {
      throw new DOMException("blocked", "SecurityError");
    };
    const spies = [
      vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked),
      vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked),
    ];
    const group = renderSwitcher();
    await user.click(within(group).getByRole("radio", { name: "Dark" }));
    expect(html).toHaveAttribute("data-theme", "dark");
    spies.forEach((spy) => spy.mockRestore());
  });

  it("is reachable with the keyboard", async () => {
    const user = userEvent.setup();
    const group = renderSwitcher();
    await user.tab();
    expect(within(group).getByRole("radio", { name: "System" })).toHaveFocus();
  });

  it("lives in the page header", async () => {
    render(<App />, { wrapper: createWrapper() });
    expect(within(screen.getByRole("banner")).getByRole("group", { name: "Theme" })).toBeInTheDocument();
    await screen.findByRole("region", { name: "Data freshness" });
  });
});
