import { lazy, Suspense } from "react";
import { gapSeries, noDataDates } from "../lib/series";
import { Skeleton } from "./QueryBoundary";

const TrendChart = lazy(() => import("./TrendChart"));

interface Props<D extends { date: string; has_data: boolean }> {
  title: string;
  days: D[];
  pick: (day: D) => number;
  format: (value: number) => string;
  kind: "area" | "bar";
}

export function Chart<D extends { date: string; has_data: boolean }>({ days, pick, ...rest }: Props<D>) {
  return (
    <Suspense fallback={<Skeleton className="h-60" />}>
      <TrendChart {...rest} data={gapSeries(days, pick)} noData={noDataDates(days)} />
    </Suspense>
  );
}
