import { render, screen } from "@testing-library/react";
import { ScrollArea } from "./components/Panel";

// jsdom has no layout: fake the sizes the browser would report.
function sizes(scroll: number, client: number) {
  return [
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(scroll),
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(client),
  ];
}

describe("ScrollArea", () => {
  afterEach(() => vi.restoreAllMocks());

  it("is a named tab stop when its content overflows, so keyboard users can scroll it", () => {
    sizes(600, 300);
    render(<ScrollArea label="Wide table, scrollable" className="overflow-x-auto">content</ScrollArea>);
    expect(screen.getByRole("region", { name: "Wide table, scrollable" })).toHaveAttribute("tabindex", "0");
  });

  it("is not a tab stop when everything fits", () => {
    sizes(300, 300);
    render(<ScrollArea label="Narrow table, scrollable" className="overflow-x-auto">content</ScrollArea>);
    expect(screen.getByRole("region", { name: "Narrow table, scrollable" })).not.toHaveAttribute("tabindex");
  });
});
