import { useId } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatCompact, formatShortDate } from "../lib/format";

export interface TrendChartProps {
  title: string;
  data: { date: string; value: number | null }[];
  noData: string[];
  format: (value: number) => string;
  kind: "area" | "bar";
}

const axis = { tick: { fill: "var(--color-muted)", fontSize: 12 }, tickLine: false, axisLine: false } as const;

// matchMedia is missing in jsdom, hence the optional call.
const animate = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// A bar owns its whole slot, but an area chart plots points: its empty stretch runs from the
// previous point to the next one, so the band is stretched to those neighbours.
function shadedSpan(data: TrendChartProps["data"], date: string, kind: TrendChartProps["kind"]) {
  if (kind === "bar") return [date, date];
  const i = data.findIndex((p) => p.date === date);
  return [data[Math.max(i - 1, 0)]!.date, data[Math.min(i + 1, data.length - 1)]!.date];
}

// Days without data are a gap (null value) inside a shaded band, the same cue for both kinds.
// Dots keep a day with data visible when both of its neighbours are gaps.
// Default export so Chart.tsx can lazy-load it: recharts stays out of the first bundle.
export default function TrendChart({ title, data, noData, format, kind }: TrendChartProps) {
  const titleId = useId();
  const color = kind === "area" ? "var(--color-accent)" : "var(--color-series-2)";
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="var(--color-line)" />
      <XAxis dataKey="date" tickFormatter={formatShortDate} minTickGap={24} {...axis} />
      <YAxis tickFormatter={formatCompact} width={48} {...axis} />
      {noData.map((date) => {
        const [x1, x2] = shadedSpan(data, date, kind);
        return <ReferenceArea key={date} x1={x1} x2={x2} fill="var(--color-muted)" fillOpacity={0.14} ifOverflow="visible" />;
      })}
      <Tooltip
        formatter={(value) => format(Number(value))}
        labelFormatter={(label) => formatShortDate(String(label))}
        contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-line)", borderRadius: 8 }}
        itemStyle={{ color: "var(--color-fg)" }}
        labelStyle={{ color: "var(--color-muted)" }}
        cursor={{ stroke: "var(--color-line)", fill: "var(--color-line)", fillOpacity: 0.4 }}
      />
    </>
  );

  return (
    <figure aria-labelledby={titleId}>
      <figcaption className="mb-2 flex items-baseline justify-between gap-2 text-sm font-medium text-muted">
        <span id={titleId}>{title}</span>
        {noData.length > 0 && <span className="text-xs font-normal">Shaded: no data</span>}
      </figcaption>
      <ResponsiveContainer width="100%" height={220}>
        {kind === "area" ? (
          <AreaChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
            {common}
            <Area
              dataKey="value"
              name={title}
              stroke={color}
              strokeWidth={2}
              fill={color}
              fillOpacity={0.12}
              dot={{ r: 2, fill: color, strokeWidth: 0 }}
              isAnimationActive={animate}
            />
          </AreaChart>
        ) : (
          <BarChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
            {common}
            <Bar dataKey="value" name={title} fill={color} radius={[3, 3, 0, 0]} isAnimationActive={animate} />
          </BarChart>
        )}
      </ResponsiveContainer>
    </figure>
  );
}
