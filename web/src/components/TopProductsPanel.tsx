import { useState } from "react";
import type { Country, DateRange } from "../api/client";
import { useTopProducts } from "../api/hooks";
import { formatInt, formatMoney } from "../lib/format";
import { Field, Panel, selectClass } from "./Panel";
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
          <div className="overflow-x-auto rounded-xl border border-line">
            <table aria-label="Top products by sales" className="w-full text-sm tabular-nums">
              <thead className="text-left text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className={th}>#</th>
                  <th className={th}>Model</th>
                  <th className={`${th} hidden sm:table-cell`}>Family</th>
                  <th className={`${th} text-right`}>Units</th>
                  <th className={`${th} text-right`}>Sales (EUR)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line border-t border-line">
                {items.map((p) => (
                  <tr key={p.model_code}>
                    <td className={`${td} text-muted`}>{p.rank}</td>
                    <td className={td}>
                      <div className="font-medium">{p.model_name}</div>
                      <div className="text-xs text-muted">{p.model_code}</div>
                    </td>
                    <td className={`${td} hidden sm:table-cell`}>{p.family}</td>
                    <td className={`${td} text-right`}>{formatInt(p.units)}</td>
                    <td className={`${td} text-right`}>{formatMoney(p.sales_net_eur, "EUR")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </QueryBoundary>
    </Panel>
  );
}
