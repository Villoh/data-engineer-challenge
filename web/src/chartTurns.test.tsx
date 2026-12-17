import { render, screen } from "@testing-library/react";
import { Chart } from "./components/Chart";

const days = [
  { date: "2026-11-01", has_data: true, v: 1 },
  { date: "2026-11-02", has_data: true, v: 2 },
];

function TwoCharts({ first }: { first: boolean }) {
  return (
    <>
      {first && <Chart title="First" kind="area" series="primary" days={days} pick={(d) => d.v} format={String} />}
      <Chart title="Second" kind="bar" series="secondary" days={days} pick={(d) => d.v} format={String} />
    </>
  );
}

// Charts mount one at a time; a chart that leaves before its turn must not hold the others back.
describe("chart turns", () => {
  it("mounts every chart, one after the other", async () => {
    render(<TwoCharts first />);
    expect(await screen.findByRole("figure", { name: "First" })).toBeInTheDocument();
    expect(await screen.findByRole("figure", { name: "Second" })).toBeInTheDocument();
  });

  it("does not wait for a chart that unmounted before its turn", async () => {
    const { rerender } = render(<TwoCharts first />);
    rerender(<TwoCharts first={false} />);
    expect(await screen.findByRole("figure", { name: "Second" })).toBeInTheDocument();
  });
});
