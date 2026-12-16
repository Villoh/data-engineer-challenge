import type { CountryDay } from "../api/client";
import { formatInt, formatMoney } from "../lib/format";
import { ScrollArea } from "./Panel";

const th = "whitespace-nowrap px-3 py-2 font-medium";
// Tickets and units are dropped on narrow screens so sales and returns stay visible without scrolling.
const secondary = "hidden text-right sm:table-cell";
const dateCell = "text-left font-normal";
const td = "whitespace-nowrap px-3 py-2";

export function DailyTable({ days }: { days: CountryDay[] }) {
  return (
    <ScrollArea label="Daily KPIs, scrollable" className="max-h-96 overflow-auto">
      <table aria-label="Daily KPIs" className="w-full text-sm tabular-nums">
        <thead className="sticky top-0 bg-surface text-left text-xs uppercase tracking-wide text-muted shadow-[0_1px_0_var(--color-line)]">
          <tr>
            <th scope="col" className={th}>
              Date
            </th>
            <th scope="col" className={`${th} ${secondary}`}>
              Tickets
            </th>
            <th scope="col" className={`${th} ${secondary}`}>
              Units
            </th>
            <th scope="col" className={`${th} text-right`}>
              Sales
            </th>
            <th scope="col" className={`${th} text-right`}>
              Returns
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {days.map((day) =>
            day.has_data ? (
              <tr key={day.date}>
                <th scope="row" className={`${td} ${dateCell}`}>
                  {day.date}
                </th>
                <td className={`${td} ${secondary}`}>{formatInt(day.tickets)}</td>
                <td className={`${td} ${secondary}`}>{formatInt(day.sales_units)}</td>
                <td className={`${td} text-right`}>{formatMoney(day.sales_net_eur, "EUR")}</td>
                <td className={`${td} text-right`}>{formatMoney(day.returns_net_eur, "EUR")}</td>
              </tr>
            ) : (
              <tr key={day.date} className="bg-page/60 text-muted">
                <th scope="row" className={`${td} ${dateCell}`}>
                  {day.date}
                </th>
                <td className={`${td} text-right italic`} colSpan={4}>
                  No data
                </td>
              </tr>
            ),
          )}
        </tbody>
      </table>
    </ScrollArea>
  );
}
