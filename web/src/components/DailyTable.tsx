import { useId, useState } from "react";
import type { CountryDay } from "../api/client";
import { formatInt, formatMoney } from "../lib/format";
import { buttonClass, ScrollArea } from "./Panel";

// Ten rows give a fortnight at a glance; the rest is one click away instead of a clipped scroll box.
const COLLAPSED_ROWS = 10;

const th = "whitespace-nowrap px-2 py-2.5 font-semibold sm:px-3";
// Tickets and units are dropped on narrow screens so sales and returns stay visible without scrolling.
const secondary = "hidden text-right sm:table-cell";
const dateCell = "text-left font-medium";
const td = "whitespace-nowrap px-1.5 py-2.5 min-[24rem]:px-2 sm:px-3";

export function DailyTable({ days }: { days: CountryDay[] }) {
  const tableId = useId();
  const [expanded, setExpanded] = useState(false);
  const collapsible = days.length > COLLAPSED_ROWS;
  const shown = expanded || !collapsible ? days : days.slice(0, COLLAPSED_ROWS);

  return (
    <div className="space-y-3">
      <ScrollArea label="Daily KPIs, scrollable" className="overflow-x-auto">
        <table id={tableId} className="w-full text-xs min-[24rem]:text-sm">
          <caption className="sr-only">Daily KPIs</caption>
          <thead className="bg-sunken text-left text-xs tracking-wide text-muted uppercase">
            <tr className="border-b border-line">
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
            {shown.map((day) =>
              day.has_data ? (
                <tr key={day.date} className="transition-colors duration-(--duration-fast) hover:bg-sunken/60">
                  <th scope="row" className={`${td} ${dateCell}`}>
                    {day.date}
                  </th>
                  <td className={`${td} ${secondary}`}>{formatInt(day.tickets)}</td>
                  <td className={`${td} ${secondary}`}>{formatInt(day.sales_units)}</td>
                  <td className={`${td} text-right font-medium`}>{formatMoney(day.sales_net_eur, "EUR")}</td>
                  <td className={`${td} text-right`}>{formatMoney(day.returns_net_eur, "EUR")}</td>
                </tr>
              ) : (
                <tr key={day.date} className="bg-sunken/50 text-muted">
                  <th scope="row" className={`${td} ${dateCell} font-normal`}>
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
      {collapsible && (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={tableId}
          onClick={() => setExpanded(!expanded)}
          className={buttonClass.secondary}
        >
          {expanded ? "Show fewer days" : `Show all ${days.length} days`}
          <svg aria-hidden viewBox="0 0 12 12" width="12" height="12" className={`transition-transform duration-(--duration-base) ease-out ${expanded ? "rotate-180" : ""}`}>
            <path d="m3 4.5 3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
        </button>
      )}
    </div>
  );
}
