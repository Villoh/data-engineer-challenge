import { useState } from "react";
import type { Country, DateRange } from "../api/client";
import { useStoreKpis, useStores } from "../api/hooks";
import type { StoreSummary } from "../api/stores";
import { formatInt, formatMoney, formatRate } from "../lib/format";
import { useAnnounceChanges } from "./Announcer";
import { Chart } from "./Chart";
import { StoreIcon } from "./icons";
import { Chip, Field, KpiCard, Panel, selectClass } from "./Panel";
import { ChartSkeleton, EmptyState, ErrorState, KpiGridSkeleton, QueryBoundary, Skeleton } from "./QueryBoundary";

const KPI_GRID =
  "grid grid-cols-2 gap-3 lg:grid-cols-5 [&>:last-child]:col-span-2 lg:[&>:last-child]:col-span-1";

function StoreSkeleton() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-6 w-56" />
      <KpiGridSkeleton cards={5} layout={KPI_GRID} />
      <ChartSkeleton />
    </div>
  );
}

// Regions in alphabetical order, stores in the order the API returns them.
function byRegion(stores: StoreSummary[]) {
  const groups = new Map<string, StoreSummary[]>();
  for (const store of stores) groups.set(store.region, [...(groups.get(store.region) ?? []), store]);
  return [...groups].sort(([a], [b]) => a.localeCompare(b));
}

// Mounted with key={country}, so the chosen store resets when the country changes.
export function StorePanel({ country, range }: { country: Country; range: DateRange }) {
  const [storeCode, setStoreCode] = useState("");
  const stores = useStores(country);
  const kpis = useStoreKpis({ storeCode: storeCode || null, ...range });
  useAnnounceChanges(kpis, "Store KPIs");

  const picker = (
    <Field label="Store">
      <select className={`${selectClass} w-full sm:w-64`} value={storeCode} onChange={(e) => setStoreCode(e.target.value)}>
        <option value="">Select a store</option>
        {byRegion(stores.data?.stores ?? []).map(([region, list]) => (
          <optgroup key={region} label={region}>
            {list.map((s) => (
              <option key={s.store_code} value={s.store_code}>
                {s.store_code}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </Field>
  );

  return (
    <Panel title="Store KPIs" meta={<Chip tone="accent">{country}</Chip>} actions={picker}>
      {stores.isError && <ErrorState error={stores.error} onRetry={() => stores.refetch()} />}
      {!storeCode ? (
        <EmptyState message="Select a store to see its KPIs" icon={<StoreIcon />} />
      ) : (
        <QueryBoundary
          query={kpis}
          loadingLabel="Loading store KPIs"
          skeleton={<StoreSkeleton />}
          isEmpty={(k) => !k.days.some((d) => d.has_data)}
          emptyMessage="No data for this period"
        >
          {({ days, totals, currency, region, store_code }) => (
            <div className="space-y-6">
              <p className="flex min-h-6 flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">{store_code}</span>
                <Chip tone="accent">{region}</Chip>
                <Chip>{currency}</Chip>
              </p>
              <div className={KPI_GRID}>
                <KpiCard
                  label="Sales (local)"
                  value={formatMoney(totals.sales_net_local, currency)}
                  hint={currency}
                  series="primary"
                />
                <KpiCard label="Sales (EUR)" value={formatMoney(totals.sales_net_eur, "EUR")} hint="Converted" />
                <KpiCard label="Tickets" value={formatInt(totals.tickets)} />
                <KpiCard label="Units" value={formatInt(totals.sales_units)} hint="Sold" />
                <KpiCard
                  label="Returns rate"
                  value={formatRate(totals.returns_rate)}
                  hint={`${formatInt(totals.returns_units)} units returned`}
                />
              </div>
              <Chart
                title={`Daily sales (${currency})`}
                kind="area"
                series="primary"
                days={days}
                pick={(d) => d.sales_net_local}
                format={(v) => formatMoney(v, currency)}
              />
            </div>
          )}
        </QueryBoundary>
      )}
    </Panel>
  );
}
