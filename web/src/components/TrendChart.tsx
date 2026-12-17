import { useEffect, useId, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceArea,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatCompact, formatShortDate } from "../lib/format";
import { peak } from "../lib/series";
import { useReducedMotion } from "../motion";
import { BarsIcon, TrendIcon } from "./icons";
import { buttonClass, MetricChip, ScrollArea, type Series } from "./Panel";

export interface TrendChartProps {
  title: string;
  data: { date: string; value: number | null }[];
  noData: string[];
  format: (value: number) => string;
  kind: "area" | "bar";
  series: Series;
  // Called once the chart has committed, so the next chart can take its turn.
  onMounted?: () => void;
}

const COLOUR: Record<Series, string> = { primary: "var(--color-accent)", secondary: "var(--color-series-2)" };
const axis = { tick: { fill: "var(--color-muted)", fontSize: 12 }, tickLine: false, axisLine: false } as const;
const margin = { left: 0, right: 12, top: 24, bottom: 0 };


// A bar owns its whole slot, but an area chart plots points: its empty stretch runs from the
// previous point to the next one, so the band is stretched to those neighbours.
function shadedSpan(data: TrendChartProps["data"], date: string, kind: TrendChartProps["kind"]) {
  if (kind === "bar") return [date, date];
  const i = data.findIndex((p) => p.date === date);
  return [data[Math.max(i - 1, 0)]!.date, data[Math.min(i + 1, data.length - 1)]!.date];
}

function HatchSwatch({ id }: { id: string }) {
  return (
    <svg aria-hidden width="14" height="10" className="shrink-0 rounded-[2px] border border-line">
      <rect width="14" height="10" fill={`url(#${id})`} />
    </svg>
  );
}

// Days without data are a gap (null value) inside a hatched band, the same cue for both kinds.
// Dots keep a day with data visible when both of its neighbours are gaps; a real zero is drawn
// as a thin stub so it does not read as a missing day.
// Default export so Chart.tsx can lazy-load it: recharts stays out of the first bundle.
export default function TrendChart({ title, data, noData, format, kind, series, onMounted }: TrendChartProps) {
  const id = useId();
  const [titleId, hatchId, fillId, peakId, gapsId, tableId] = ["title", "hatch", "fill", "peak", "gaps", "table"].map(
    (part) => `${id}${part}`,
  ) as [string, string, string, string, string, string];
  const [showTable, setShowTable] = useState(false);
  const colour = COLOUR[series];
  const top = peak(data);
  const reducedMotion = useReducedMotion();
  useEffect(() => onMounted?.(), [onMounted]);
  // Series draw in on first paint and morph between values on data or filter changes.
  const motion = { isAnimationActive: !reducedMotion, animationDuration: 600, animationEasing: "ease-out" as const };

  const common = (
    <>
      <defs>
        <pattern id={hatchId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" fill="var(--color-sunken)" />
          <line x1="0" y1="0" x2="0" y2="6" stroke="var(--color-border-strong)" strokeWidth="1" />
        </pattern>
        <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={colour} stopOpacity={0.28} />
          <stop offset="100%" stopColor={colour} stopOpacity={0.02} />
        </linearGradient>
      </defs>
      <CartesianGrid vertical={false} stroke="var(--color-line)" strokeDasharray="3 5" />
      <XAxis dataKey="date" tickFormatter={formatShortDate} minTickGap={28} tickMargin={8} {...axis} />
      <YAxis tickFormatter={formatCompact} width={44} {...axis} />
      {noData.map((date) => {
        const [x1, x2] = shadedSpan(data, date, kind);
        return <ReferenceArea key={date} x1={x1} x2={x2} fill={`url(#${hatchId})`} ifOverflow="visible" />;
      })}
      <Tooltip
        cursor={kind === "bar" ? { fill: "var(--color-sunken)" } : { stroke: "var(--color-border-strong)", strokeDasharray: "3 3" }}
        content={({ active, payload, label }) => {
          if (!active || !payload?.length) return null;
          const value = payload[0]?.value;
          return (
            <div className="rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-raised">
              <p className="text-xs text-muted">{formatShortDate(String(label))}</p>
              <p className="mt-0.5 flex items-center gap-2 font-semibold">
                <MetricChip icon={kind === "area" ? <TrendIcon /> : <BarsIcon />} series={series} />
                {typeof value === "number" ? format(value) : "No data"}
              </p>
            </div>
          );
        }}
      />
      {top && (
        <ReferenceDot
          x={top.date}
          y={top.value}
          r={kind === "area" ? 4.5 : 0}
          fill={colour}
          stroke="var(--color-surface)"
          strokeWidth={2}
          // A surface-coloured halo keeps the label legible over the gradient or a hatched band.
          label={{
            value: formatCompact(top.value),
            position: "top",
            offset: 8,
            fill: "var(--color-fg)",
            fontSize: 12,
            fontWeight: 600,
            stroke: "var(--color-surface)",
            strokeWidth: 4,
            paintOrder: "stroke",
          }}
        />
      )}
    </>
  );

  return (
    // The SVG is hidden from assistive technology: the description and the data table carry the content.
    <figure aria-labelledby={titleId} aria-describedby={`${top ? peakId : ""} ${gapsId}`.trim()} className="min-w-0">
      <figcaption className="mb-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <span id={titleId} className="flex items-center gap-2 text-sm font-semibold">
          <MetricChip icon={kind === "area" ? <TrendIcon /> : <BarsIcon />} series={series} />
          {title}
        </span>
        {top && (
          <span id={peakId} className="text-xs text-muted">
            Peak <span className="font-semibold text-fg">{format(top.value)}</span> on {formatShortDate(top.date)}.
          </span>
        )}
      </figcaption>
      <span id={gapsId} className="sr-only">
        {noData.length} of {data.length} days without data.
      </span>
      <div aria-hidden="true" className="h-(--chart-height)">
        <ResponsiveContainer width="100%" height="100%">
          {kind === "area" ? (
            <AreaChart data={data} margin={margin} accessibilityLayer={false}>
              {common}
              <Area
                dataKey="value"
                name={title}
                stroke={colour}
                strokeWidth={2}
                fill={`url(#${fillId})`}
                dot={{ r: 1.5, fill: colour, strokeWidth: 0 }}
                activeDot={{ r: 5, fill: colour, stroke: "var(--color-surface)", strokeWidth: 2 }}
                {...motion}
              />
            </AreaChart>
          ) : (
            <BarChart data={data} margin={margin} barCategoryGap="22%" accessibilityLayer={false}>
              {common}
              <Bar
                dataKey="value"
                name={title}
                fill={colour}
                radius={[3, 3, 0, 0]}
                minPointSize={(value) => (value === 0 ? 2 : 0)}
                {...motion}
              />
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        {noData.length > 0 ? (
          <p className="flex items-center gap-2 text-xs text-muted">
            <HatchSwatch id={hatchId} />
            Hatched: no data
          </p>
        ) : (
          <span />
        )}
        <button
          type="button"
          aria-expanded={showTable}
          aria-controls={tableId}
          onClick={() => setShowTable(!showTable)}
          className={`${buttonClass.secondary} min-h-9 px-3 text-xs`}
        >
          {showTable ? "Hide table" : "Show table"}
        </button>
      </div>
      {showTable && (
        <ScrollArea label={`${title} data, scrollable`} className="mt-3 max-h-72 overflow-auto">
          <table id={tableId} className="w-full text-sm">
            <caption className="sr-only">{title}</caption>
            <thead className="sticky top-0 bg-sunken text-left text-xs tracking-wide text-muted uppercase">
              <tr>
                <th scope="col" className="px-3 py-2 font-semibold">
                  Date
                </th>
                <th scope="col" className="px-3 py-2 text-right font-semibold">
                  Value
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.map(({ date, value }) => (
                <tr key={date}>
                  <th scope="row" className="px-3 py-2 text-left font-medium">
                    {date}
                  </th>
                  <td className={`px-3 py-2 text-right ${value === null ? "text-muted italic" : ""}`}>
                    {value === null ? "No data" : format(value)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollArea>
      )}
    </figure>
  );
}
