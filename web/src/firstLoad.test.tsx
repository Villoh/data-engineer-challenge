import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import App from "./App";
import { problem } from "./test/handlers";
import { server } from "./test/server";
import { createWrapper } from "./test/wrapper";

// Until the first load the API answers 503 problem+json on /v1/meta/freshness.
const notLoadedYet = () =>
  http.get("*/v1/meta/freshness", () =>
    problem(503, "Read model unavailable", "nothing has been loaded into the warehouse yet"),
  );

describe("before the first load", () => {
  it("shows a calm message instead of an error", async () => {
    server.use(notLoadedYet());
    render(<App />, { wrapper: createWrapper() });

    expect(await screen.findByRole("heading", { name: "No data yet" })).toBeInTheDocument();
    expect(screen.getByText(/first load has not finished/i)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Country KPIs" })).not.toBeInTheDocument();
  });

  it("shows the dashboard once the data is there and the user checks again", async () => {
    const user = userEvent.setup();
    server.use(notLoadedYet());
    render(<App />, { wrapper: createWrapper() });
    await screen.findByRole("heading", { name: "No data yet" });

    server.resetHandlers();
    await user.click(screen.getByRole("button", { name: "Check again" }));

    expect(await screen.findByRole("region", { name: "Country KPIs" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "No data yet" })).not.toBeInTheDocument();
  });

  it("keeps showing other freshness failures as errors", async () => {
    server.use(http.get("*/v1/meta/freshness", () => problem(500, "Internal Server Error", "boom")));
    render(<App />, { wrapper: createWrapper() });

    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    expect(screen.queryByRole("heading", { name: "No data yet" })).not.toBeInTheDocument();
  });
});
