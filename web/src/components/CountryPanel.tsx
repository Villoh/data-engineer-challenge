import { useId } from "react";
import type { Country, CountryDailyKpis, DateRange } from "../api/client";
import { useCountryKpis } from "../api/hooks";
import { isSettling, previousRange, rangeDays } from "../lib/dates";
import { formatInt, formatMoney } from "../lib/format";
import { change } from "../lib/series";
import { useAnnounceChanges } from "./Announcer";
import { AnimatedNumber } from "./AnimatedNumber";
import { Chart } from "./Chart";
import { DailyTable } from "./DailyTable";
import { CurrencyNote } from "./CurrencyNote";
import { Delta } from "./Delta";
import { BoxIcon, ReceiptIcon, ReturnIcon, TrendIcon } from "./icons";
import { Chip, KpiCard, Panel } from "./Panel";
import { ChartSkeleton, KpiGridSkeleton, QueryBoundary, Skeleton, TableSkeleton } from "./QueryBoundary";

type Totals = CountryDailyKpis["totals"];

// Sales leads (full row, two columns on wide screens); on two columns the last card spans the row
// so no card is left alone.
// Count-up frames are fractional: integers are rounded so a figure never shows decimals mid-count.
const eur = (v: number) => formatMoney(v, "EUR");
const int = (v: number) => formatInt(Math.round(v));

const KPI_GRID =
  "grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5 [&>:first-child]:col-span-2 sm:[&>:first-child]:col-span-3 lg:[&>:first-child]:col-span-2 [&>:last-child]:col-span-2 sm:[&>:last-child]:col-span-1";
const CHART_GRID = "grid gap-6 lg:grid-cols-2";

function CountrySkeleton() {
  return (
    <div className="space-y-6">
      <KpiGridSkeleton cards={4} layout={KPI_GRID} featuredFirst />
      <div className={CHART_GRID}>
        <ChartSkeleton />
        <ChartSkeleton />
      </div>
      <TableSkeleton rows={10} />
      <Skeleton className="h-11 w-40" />
    </div>
  );
}

interface Props {
  country: Country;
  range: DateRange;
  lastBusinessDate: string;
}

export function CountryPanel({ country, range, lastBusinessDate }: Props) {
  const query = useCountryKpis({ country, ...range });
  useAnnounceChanges(query, "Country KPIs");
  // Same endpoint, the period of the same length just before. Compared only when it is at least as
  // complete as the current one: with fewer days of data (history starting inside it, a failure)
  // the change would be an artefact, not a trend.
  const previous = useCountryKpis({ country, ...previousRange(range) });
  const dataDays = (days?: { has_data: boolean }[]) => days?.filter((d) => d.has_data).length ?? 0;
  const previousDays = dataDays(previous.data?.days);
  const before =
    previous.data && previousDays > 0 && previousDays >= dataDays(query.data?.days) ? previous.data.totals : null;
  const provisional = isSettling(range, lastBusinessDate);
  const noteId = useId();
  const days = rangeDays(range);

  const delta = (pick: (t: Totals) => number, totals: Totals, upIsGood = true) => {
    const ratio = before ? change(pick(totals), pick(before)) : null;
    if (ratio === null) return undefined;
    return <Delta ratio={ratio} days={days} upIsGood={upIsGood} provisionalNoteId={provisional ? noteId : undefined} />;
  };

  return (
    <Panel
      title="Country KPIs"
      meta={<Chip tone="accent">{country}</Chip>}
      note={<CurrencyNote country={country} target={query.data?.currency ?? "EUR"} />}
    >
      <QueryBoundary
        query={query}
        loadingLabel="Loading country KPIs"
        skeleton={<CountrySkeleton />}
        isEmpty={(kpis) => !kpis.days.some((d) => d.has_data)}
        emptyMessage="No data for this period"
      >
        {({ days: daily, totals }) => (
          <div className="space-y-6">
            <div className="space-y-3">
              <div className={KPI_GRID}>
                <KpiCard
                  label="Sales"
                  icon={<TrendIcon />}
                  value={<AnimatedNumber value={totals.sales_net_eur} format={eur} />}
                  hint="Net, EUR"
                  series="primary"
                  featured
                  delta={delta((t) => t.sales_net_eur, totals)}
                />
                <KpiCard
                  label="Returns"
                  icon={<ReturnIcon />}
                  value={<AnimatedNumber value={totals.returns_net_eur} format={eur} />}
                  hint="Net, EUR"
                  series="secondary"
                  delta={delta((t) => t.returns_net_eur, totals, false)}
                />
                <KpiCard label="Tickets" icon={<ReceiptIcon />} value={<AnimatedNumber value={totals.tickets} format={int} />} delta={delta((t) => t.tickets, totals)} />
                <KpiCard
                  label="Units"
                  icon={<BoxIcon />}
                  value={<AnimatedNumber value={totals.sales_units} format={int} />}
                  hint="Sold"
                  delta={delta((t) => t.sales_units, totals)}
                />
              </div>
              {before && provisional && (
                <p id={noteId} className="text-xs text-muted">
                  Provisional: the last days are still settling. About 2% of sales lines arrive 1 to 5 days late, so
                  the latest totals can still grow.
                </p>
              )}
            </div>
            <div className={CHART_GRID}>
              <Chart
                title="Daily sales (EUR)"
                kind="area"
                series="primary"
                days={daily}
                pick={(d) => d.sales_net_eur}
                format={(v) => formatMoney(v, "EUR")}
              />
              <Chart
                title="Daily returns (EUR)"
                kind="bar"
                series="secondary"
                days={daily}
                pick={(d) => d.returns_net_eur}
                format={(v) => formatMoney(v, "EUR")}
              />
            </div>
            <DailyTable days={daily} />
          </div>
        )}
      </QueryBoundary>
    </Panel>
  );
}
