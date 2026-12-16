import { useState } from "react";
import type { Country, DateRange } from "../api/client";
import { useTopProducts } from "../api/hooks";
import { formatInt, formatMoney } from "../lib/format";
import { Field, Panel, ScrollArea, selectClass } from "./Panel";
import { QueryBoundary } from "./QueryBoundary";

const LIMITS = [5, 10, 20, 50];
const th = "whitespace-nowrap px-3 py-2 font-medium";
const td = "whitespace-nowrap px-3 py-2";

export function TopProductsPanel({ country, range }: { country: Country; range: DateRange }) {
  const [limit, setLimit] = useState(10);
  const query = useTopProducts({ country, ...range, limit });

  const picker = (
    <Field label="Limit">
      <select className={selectClass} value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
        {LIMITS.map((l) => (
          <option key={l}>{l}</option>
        ))}
      </select>
    </Field>
  );

  return (
    <Panel title="Top products" actions={picker}>
      <QueryBoundary
        query={query}
        loadingLabel="Loading top products"
        isEmpty={(top) => top.items.length === 0}
        emptyMessage="No products sold in this period"
      >
        {({ items }) => (
          <ScrollArea label="Top products, scrollable" className="overflow-x-auto">
            <table aria-label="Top products by sales" className="w-full text-sm tabular-nums">
              <thead className="text-left text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th scope="col" className={th}>
                    #
                  </th>
                  <th scope="col" className={th}>
                    Model
                  </th>
                  <th scope="col" className={`${th} hidden sm:table-cell`}>
                    Family
                  </th>
                  <th scope="col" className={`${th} text-right`}>
                    Units
                  </th>
                  <th scope="col" className={`${th} text-right`}>
                    Sales (EUR)
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line border-t border-line">
                {items.map((p) => (
                  <tr key={p.model_code}>
                    <td className={`${td} text-muted`}>{p.rank}</td>
                    <th scope="row" className={`${td} text-left font-normal`}>
                      <div className="font-medium">{p.model_name}</div>
                      <div className="text-xs text-muted">{p.model_code}</div>
                    </th>
                    <td className={`${td} hidden sm:table-cell`}>{p.family}</td>
                    <td className={`${td} text-right`}>{formatInt(p.units)}</td>
                    <td className={`${td} text-right`}>{formatMoney(p.sales_net_eur, "EUR")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollArea>
        )}
      </QueryBoundary>
    </Panel>
  );
}
