import { lazy, Suspense } from "react";
import { gapSeries, noDataDates } from "../lib/series";
import type { Series } from "./Panel";
import { ChartSkeleton } from "./QueryBoundary";

const TrendChart = lazy(() => import("./TrendChart"));

interface Props<D extends { date: string; has_data: boolean }> {
  title: string;
  days: D[];
  pick: (day: D) => number;
  format: (value: number) => string;
  kind: "area" | "bar";
  series: Series;
}

export function Chart<D extends { date: string; has_data: boolean }>({ days, pick, ...rest }: Props<D>) {
  return (
    <Suspense fallback={<ChartSkeleton />}>
      <TrendChart {...rest} data={gapSeries(days, pick)} noData={noDataDates(days)} />
    </Suspense>
  );
}
