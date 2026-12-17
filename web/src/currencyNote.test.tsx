import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { chooseOption } from "./test/choose";
import { createWrapper } from "./test/wrapper";

const NOTE = "Amounts in EUR, converted from GBP at each day's rate";

describe("currency note", () => {
  it("is hidden for a country whose stores sell in EUR", async () => {
    render(<App />, { wrapper: createWrapper() });
    await screen.findByRole("group", { name: "Sales" });
    expect(screen.queryByText(NOTE)).not.toBeInTheDocument();
  });

  it("explains the conversion in the country and top products headers for a non-EUR country", async () => {
    const user = userEvent.setup();
    render(<App />, { wrapper: createWrapper() });
    await screen.findByRole("group", { name: "Sales" });
    await chooseOption(user, "Country", "GB");
    for (const name of ["Country KPIs", "Top products"]) {
      const region = screen.getByRole("region", { name });
      await waitFor(() => expect(within(region).getByText(NOTE)).toBeInTheDocument());
    }
  });
});
