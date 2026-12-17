import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { gapSeries, noDataDates } from "../lib/series";
import type { Series } from "./Panel";
import { ChartSkeleton } from "./QueryBoundary";

const TrendChart = lazy(() => import("./TrendChart"));

// The first render of a Recharts chart is the heaviest work on the page; mounting all of them in one
// commit made a single long task. Charts take turns instead: each mounts in its own task once the
// previous one has committed, behind a skeleton of the same size.
let turns: Promise<void> = Promise.resolve();

function useChartTurn() {
  const [ready, setReady] = useState(false);
  const release = useRef<() => void>(() => {});
  useEffect(() => {
    let active = true;
    const committed = new Promise<void>((resolve) => (release.current = resolve));
    const mine = turns.then(() => new Promise<void>((resolve) => setTimeout(resolve, 0)));
    turns = mine.then(() => committed);
    mine.then(() => (active ? setReady(true) : release.current()));
    return () => {
      active = false;
      release.current();
    };
  }, []);
  return [ready, () => release.current()] as const;
}

interface Props<D extends { date: string; has_data: boolean }> {
  title: string;
  days: D[];
  pick: (day: D) => number;
  format: (value: number) => string;
  kind: "area" | "bar";
  series: Series;
}

export function Chart<D extends { date: string; has_data: boolean }>({ days, pick, ...rest }: Props<D>) {
  const [ready, done] = useChartTurn();
  if (!ready) return <ChartSkeleton />;
  return (
    <Suspense fallback={<ChartSkeleton />}>
      <TrendChart {...rest} data={gapSeries(days, pick)} noData={noDataDates(days)} onMounted={done} />
    </Suspense>
  );
}
