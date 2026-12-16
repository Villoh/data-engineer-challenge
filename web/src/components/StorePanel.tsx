import { useState } from "react";
import type { Country, DateRange } from "../api/client";
import { useStoreKpis, useStores } from "../api/hooks";
import { formatInt, formatMoney, formatRate } from "../lib/format";
import { gapSeries } from "../lib/series";
import { Field, KpiCard, Panel, selectClass } from "./Panel";
import { ErrorState, KpiSkeleton, QueryBoundary } from "./QueryBoundary";
import { TrendChart } from "./TrendChart";

// Mounted with key={country}, so the chosen store resets when the country changes.
export function StorePanel({ country, range }: { country: Country; range: DateRange }) {
  const [storeCode, setStoreCode] = useState("");
  const stores = useStores(country);
  const kpis = useStoreKpis({ storeCode: storeCode || null, ...range });

  const picker = (
    <Field label="Store">
      <select className={selectClass} value={storeCode} onChange={(e) => setStoreCode(e.target.value)}>
        <option value="">Select a store</option>
        {stores.data?.stores.map((s) => (
          <option key={s.store_code} value={s.store_code}>
            {s.store_code} · {s.region}
          </option>
        ))}
      </select>
    </Field>
  );

  return (
    <Panel title="Store KPIs" actions={picker}>
      {stores.isError && <ErrorState error={stores.error} onRetry={() => stores.refetch()} />}
      {!storeCode ? (
        <p className="rounded-xl border border-dashed border-line px-4 py-10 text-center text-sm text-muted">
          Select a store to see its KPIs
        </p>
      ) : (
        <QueryBoundary
          query={kpis}
          loadingLabel="Loading store KPIs"
          skeleton={<KpiSkeleton />}
          isEmpty={(k) => !k.days.some((d) => d.has_data)}
          emptyMessage="No data for this period"
        >
          {({ days, totals, currency, region, store_code }) => (
            <div className="space-y-6">
              <p className="flex items-center gap-2 text-sm text-muted">
                <span className="font-medium text-fg">{store_code}</span>
                <span className="rounded-full bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent">{region}</span>
                <span>{currency}</span>
              </p>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-5 [&>:last-child]:col-span-2 lg:[&>:last-child]:col-span-1">
                <KpiCard label="Sales (local)" value={formatMoney(totals.sales_net_local, currency)} hint={currency} />
                <KpiCard label="Sales (EUR)" value={formatMoney(totals.sales_net_eur, "EUR")} hint="Converted" />
                <KpiCard label="Tickets" value={formatInt(totals.tickets)} />
                <KpiCard label="Units" value={formatInt(totals.sales_units)} hint="Sold" />
                <KpiCard
                  label="Returns rate"
                  value={formatRate(totals.returns_rate)}
                  hint={`${formatInt(totals.returns_units)} units returned`}
                />
              </div>
              <TrendChart
                title={`Daily sales (${currency})`}
                kind="area"
                data={gapSeries(days, (d) => d.sales_net_local)}
                format={(v) => formatMoney(v, currency)}
              />
            </div>
          )}
        </QueryBoundary>
      )}
    </Panel>
  );
}
