import { screen, within, type BoundFunctions, type queries } from "@testing-library/react";
import type userEvent from "@testing-library/user-event";

type User = ReturnType<typeof userEvent.setup>;

// Picks an option of one of the custom selects (APG select-only combobox) the way a user does:
// open it, then click the option in its listbox.
export async function chooseOption(user: User, name: string, option: string | RegExp, scope: BoundFunctions<typeof queries> = screen) {
  const combobox = await scope.findByRole("combobox", { name });
  if (combobox.getAttribute("aria-expanded") !== "true") await user.click(combobox);
  const listbox = await screen.findByRole("listbox", { name });
  await user.click(await within(listbox).findByRole("option", { name: option }));
}

// The options a custom select offers, read from its listbox.
export async function optionsOf(user: User, name: string) {
  const combobox = await screen.findByRole("combobox", { name });
  await user.click(combobox);
  const names = within(await screen.findByRole("listbox", { name })).getAllByRole("option").map((o) => o.textContent);
  await user.keyboard("{Escape}");
  return names;
}
