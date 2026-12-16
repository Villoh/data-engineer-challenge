import type { Country, DateRange } from "../api/client";
import { useCountryKpis } from "../api/hooks";
import { formatInt, formatMoney } from "../lib/format";
import { gapSeries } from "../lib/series";
import { DailyTable } from "./DailyTable";
import { KpiCard, Panel } from "./Panel";
import { KpiSkeleton, QueryBoundary } from "./QueryBoundary";
import { TrendChart } from "./TrendChart";

export function CountryPanel({ country, range }: { country: Country; range: DateRange }) {
  const query = useCountryKpis({ country, ...range });
  return (
    <Panel title="Country KPIs">
      <QueryBoundary
        query={query}
        loadingLabel="Loading country KPIs"
        skeleton={<KpiSkeleton />}
        isEmpty={(kpis) => !kpis.days.some((d) => d.has_data)}
        emptyMessage="No data for this period"
      >
        {({ days, totals }) => (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <KpiCard label="Sales" value={formatMoney(totals.sales_net_eur, "EUR")} hint="Net, EUR" />
              <KpiCard label="Returns" value={formatMoney(totals.returns_net_eur, "EUR")} hint="Net, EUR" />
              <KpiCard label="Tickets" value={formatInt(totals.tickets)} />
              <KpiCard label="Units" value={formatInt(totals.sales_units)} hint="Sold" />
            </div>
            <div className="grid gap-6 lg:grid-cols-2">
              <TrendChart
                title="Daily sales (EUR)"
                kind="area"
                data={gapSeries(days, (d) => d.sales_net_eur)}
                format={(v) => formatMoney(v, "EUR")}
              />
              <TrendChart
                title="Daily returns (EUR)"
                kind="bar"
                data={gapSeries(days, (d) => d.returns_net_eur)}
                format={(v) => formatMoney(v, "EUR")}
              />
            </div>
            <DailyTable days={days} />
          </div>
        )}
      </QueryBoundary>
    </Panel>
  );
}
