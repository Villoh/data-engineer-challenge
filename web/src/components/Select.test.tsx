import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { Select, type SelectGroup, type SelectOption } from "./Select";

const FRUIT: SelectOption<string>[] = ["Apple", "Apricot", "Banana", "Blueberry", "Cherry", "Date", "Elderberry", "Fig", "Grape", "Kiwi", "Lemon", "Mango"].map(
  (label) => ({ value: label.toLowerCase(), label }),
);

function Harness({ initial = "", groups }: { initial?: string; groups?: SelectGroup<string>[] }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <Select label="Fruit" value={value} onChange={setValue} options={groups ? undefined : FRUIT} groups={groups} placeholder="Pick one" />
      <output data-testid="value">{value}</output>
      <button type="button">after</button>
    </>
  );
}

function setup(props: Parameters<typeof Harness>[0] = {}) {
  const user = userEvent.setup();
  render(<Harness {...props} />);
  const combobox = screen.getByRole("combobox", { name: "Fruit" });
  const value = () => screen.getByTestId("value").textContent;
  const active = () => {
    const id = combobox.getAttribute("aria-activedescendant");
    return id ? document.getElementById(id)?.textContent : null;
  };
  return { user, combobox, value, active };
}

describe("Select (APG select-only combobox)", () => {
  it("opens on ArrowDown with the selected option active and keeps focus on the combobox", async () => {
    const { user, combobox, active } = setup({ initial: "cherry" });
    expect(combobox).toHaveAttribute("aria-expanded", "false");
    combobox.focus();
    await user.keyboard("{ArrowDown}");
    expect(combobox).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("listbox", { name: "Fruit" })).toBeInTheDocument();
    expect(active()).toBe("Cherry");
    expect(combobox).toHaveFocus();
  });

  it("moves with the arrows, Home, End and PageUp/PageDown, and selects with Enter", async () => {
    const { user, combobox, active, value } = setup();
    combobox.focus();
    await user.keyboard("{ArrowDown}");
    expect(active()).toBe("Apple");
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(active()).toBe("Banana");
    await user.keyboard("{ArrowUp}");
    expect(active()).toBe("Apricot");
    await user.keyboard("{End}");
    expect(active()).toBe("Mango");
    await user.keyboard("{ArrowDown}");
    expect(active()).toBe("Mango");
    await user.keyboard("{Home}");
    expect(active()).toBe("Apple");
    await user.keyboard("{PageDown}");
    expect(active()).toBe("Lemon");
    await user.keyboard("{PageUp}");
    expect(active()).toBe("Apple");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(value()).toBe("apricot");
    expect(combobox).toHaveAttribute("aria-expanded", "false");
    expect(combobox).toHaveFocus();
  });

  it("closes on Escape without changing the value, focus staying on the combobox", async () => {
    const { user, combobox, value } = setup({ initial: "fig" });
    combobox.focus();
    await user.keyboard("{ArrowDown}{ArrowDown}{Escape}");
    expect(combobox).toHaveAttribute("aria-expanded", "false");
    expect(value()).toBe("fig");
    expect(combobox).toHaveFocus();
  });

  it("accepts the active option on Tab and lets focus move on", async () => {
    const { user, combobox, value } = setup({ initial: "fig" });
    combobox.focus();
    await user.keyboard("{ArrowDown}{ArrowDown}");
    await user.tab();
    expect(value()).toBe("grape");
    expect(screen.getByRole("button", { name: "after" })).toHaveFocus();
  });

  it("jumps by typed letters, cycling on a repeated letter, open or closed", async () => {
    const { user, combobox, active } = setup();
    combobox.focus();
    await user.keyboard("b");
    expect(combobox).toHaveAttribute("aria-expanded", "true");
    expect(active()).toBe("Banana");
    await user.keyboard("b");
    expect(active()).toBe("Blueberry");
    await new Promise((r) => setTimeout(r, 600));
    await user.keyboard("ki");
    expect(active()).toBe("Kiwi");
  });

  it("selects with a pointer and closes", async () => {
    const { user, combobox, value } = setup();
    await user.click(combobox);
    await user.click(screen.getByRole("option", { name: "Mango" }));
    expect(value()).toBe("mango");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("keeps labelled groups and navigates across them", async () => {
    const groups = [
      { label: "North", options: [{ value: "n1", label: "N-1" }] },
      { label: "South", options: [{ value: "s1", label: "S-1" }, { value: "s2", label: "S-2" }] },
    ];
    const { user, combobox, active, value } = setup({ groups });
    expect(combobox).toHaveTextContent("Pick one");
    combobox.focus();
    await user.keyboard("{ArrowDown}");
    const south = screen.getByRole("group", { name: "South" });
    expect(within(south).getAllByRole("option")).toHaveLength(2);
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(active()).toBeNull();
    expect(value()).toBe("s2");
  });
});
