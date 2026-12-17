import { useState } from "react";
import type { Country, DateRange } from "../api/client";
import { useTopProducts } from "../api/hooks";
import { formatInt, formatMoney } from "../lib/format";
import { useAnnounceChanges } from "./Announcer";
import { CurrencyNote } from "./CurrencyNote";
import { Chip, Panel, ScrollArea } from "./Panel";
import { Select } from "./Select";
import { QueryBoundary, TableSkeleton } from "./QueryBoundary";

const LIMITS = [5, 10, 20, 50];
const th = "whitespace-nowrap px-2 py-2.5 font-semibold sm:px-3";
const cell = "px-1.5 py-2.5 min-[24rem]:px-2 sm:px-3";
const td = `whitespace-nowrap ${cell}`;

export function TopProductsPanel({ country, range }: { country: Country; range: DateRange }) {
  const [limit, setLimit] = useState(10);
  const query = useTopProducts({ country, ...range, limit });
  useAnnounceChanges(query, "Top products");

  const picker = (
    <Select
      label="Limit"
      value={String(limit)}
      onChange={(v) => setLimit(Number(v))}
      options={LIMITS.map((l) => ({ value: String(l), label: String(l) }))}
      className="w-20"
    />
  );

  return (
    <Panel
      title="Top products"
      meta={<Chip tone="accent">{country}</Chip>}
      // Sales here are sales_net_eur by contract.
      note={<CurrencyNote country={country} target="EUR" />}
      actions={picker}
    >
      <QueryBoundary
        query={query}
        loadingLabel="Loading top products"
        skeleton={<TableSkeleton rows={limit} />}
        isEmpty={(top) => top.items.length === 0}
        emptyMessage="No products sold in this period"
      >
        {({ items }) => {
          const best = Math.max(...items.map((p) => p.sales_net_eur), 0);
          return (
            <ScrollArea label="Top products, scrollable" className="overflow-x-auto">
              <table className="w-full text-xs min-[24rem]:text-sm">
                <caption className="sr-only">Top products by sales</caption>
                <thead className="bg-sunken text-left text-xs tracking-wide text-muted uppercase">
                  <tr className="border-b border-line">
                    <th scope="col" className={`${th} w-12`}>
                      #
                    </th>
                    <th scope="col" className={th}>
                      Model
                    </th>
                    <th scope="col" className={`${th} hidden sm:table-cell`}>
                      Family
                    </th>
                    <th scope="col" className={`${th} hidden text-right sm:table-cell`}>
                      Units
                    </th>
                    <th scope="col" className={`${th} text-right`}>
                      Sales (EUR)
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {items.map((p) => (
                    <tr key={p.model_code} className="transition-colors duration-(--duration-fast) hover:bg-sunken/60">
                      <td className={`${td} font-semibold text-muted`}>{p.rank}</td>
                      <th scope="row" className={`${cell} min-w-28 text-left font-normal`}>
                        <div className="font-semibold">{p.model_name}</div>
                        <div className="text-xs text-muted">{p.model_code}</div>
                        {/* Narrow screens drop the Units column and show the figure here instead. */}
                        <div className="text-xs text-muted sm:hidden">{formatInt(p.units)} units</div>
                      </th>
                      <td className={`${td} hidden sm:table-cell`}>
                        <Chip>{p.family}</Chip>
                      </td>
                      <td className={`${td} hidden text-right sm:table-cell`}>{formatInt(p.units)}</td>
                      <td className={`${td} text-right`}>
                        <div className="font-semibold">{formatMoney(p.sales_net_eur, "EUR")}</div>
                        {/* Share of the best seller; the figure above carries the value. */}
                        <div aria-hidden className="ms-auto mt-1.5 h-1 w-24 overflow-hidden rounded-full bg-sunken">
                          <div
                            className="h-full rounded-full bg-accent forced-colors:bg-[CanvasText] forced-colors:[forced-color-adjust:none]"
                            style={{ width: `${best > 0 ? (p.sales_net_eur / best) * 100 : 0}%` }}
                          />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollArea>
          );
        }}
      </QueryBoundary>
    </Panel>
  );
}
