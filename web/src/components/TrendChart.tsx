import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatCompact, formatShortDate } from "../lib/format";

interface Props {
  title: string;
  data: { date: string; value: number | null }[];
  format: (value: number) => string;
  kind: "area" | "bar";
}

const axis = { stroke: "var(--muted)", fontSize: 12, tickLine: false, axisLine: false } as const;

// Recharts leaves a gap for null values, which is how days without data are shown.
// Dots keep a day with data visible when both of its neighbours are gaps.
export function TrendChart({ title, data, format, kind }: Props) {
  const color = kind === "area" ? "var(--accent)" : "var(--warn)";
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="var(--line)" />
      <XAxis dataKey="date" tickFormatter={formatShortDate} minTickGap={24} {...axis} />
      <YAxis tickFormatter={formatCompact} width={48} {...axis} />
      <Tooltip
        formatter={(value) => format(Number(value))}
        labelFormatter={(label) => formatShortDate(String(label))}
        contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 8 }}
        itemStyle={{ color: "var(--fg)" }}
        labelStyle={{ color: "var(--muted)" }}
        cursor={{ stroke: "var(--line)", fill: "var(--line)", fillOpacity: 0.4 }}
      />
    </>
  );

  return (
    <figure>
      <figcaption className="mb-2 text-sm font-medium text-muted">{title}</figcaption>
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
            />
          </AreaChart>
        ) : (
          <BarChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
            {common}
            <Bar dataKey="value" name={title} fill={color} radius={[3, 3, 0, 0]} />
          </BarChart>
        )}
      </ResponsiveContainer>
    </figure>
  );
}
