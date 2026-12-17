import { createContext, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";

// Lets a panel's content send focus to the panel heading (after a retry replaces the error).
export const PanelContext = createContext<{ focusHeading: () => void } | null>(null);

interface PanelProps {
  title: string;
  // Context chips next to the title (outside the heading, so the region keeps its name).
  meta?: ReactNode;
  // A short line under the title (for example how amounts were converted).
  note?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}

export function Panel({ title, meta, note, actions, children }: PanelProps) {
  const titleId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const context = useMemo(() => ({ focusHeading: () => heading.current?.focus() }), []);
  return (
    <PanelContext.Provider value={context}>
      <section
        aria-labelledby={titleId}
        className="rounded-xl border border-line bg-surface p-3 shadow-card min-[24rem]:p-4 sm:p-6 lg:p-7"
      >
        <div className="mb-5 flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h2 ref={heading} id={titleId} tabIndex={-1} className="font-display text-2xl leading-none sm:text-[2rem]">
              {title}
            </h2>
            {meta}
            {note && <p className="basis-full text-xs text-muted">{note}</p>}
          </div>
          {actions}
        </div>
        {children}
      </section>
    </PanelContext.Provider>
  );
}

// The series a figure belongs to. Cards and chart captions carry a small tinted icon chip: the tint links
// a figure to its chart series and the icon names the metric, so nothing relies on colour alone.
export type Series = "primary" | "secondary";

const CHIP_TONE: Record<Series | "neutral", string> = {
  primary: "bg-accent-soft text-accent-ink",
  secondary: "bg-series-2-soft text-series-2",
  neutral: "border border-line bg-surface text-muted",
};

export function MetricChip({ icon, series }: { icon: ReactNode; series?: Series }) {
  return (
    <span
      aria-hidden
      className={`grid size-6 shrink-0 place-items-center rounded-full forced-colors:border forced-colors:border-[CanvasText] ${CHIP_TONE[series ?? "neutral"]}`}
    >
      {icon}
    </span>
  );
}

export function Chip({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "accent" }) {
  const colours = tone === "accent" ? "bg-accent-soft text-accent-ink" : "border border-line bg-sunken text-muted";
  return (
    <span className={`inline-flex min-h-6 items-center rounded-full px-2.5 text-xs font-semibold tracking-wide ${colours}`}>
      {children}
    </span>
  );
}

interface KpiCardProps {
  label: string;
  value: ReactNode;
  hint?: string;
  icon: ReactNode;
  series?: Series;
  // The headline figure: larger, on a softly tinted surface.
  featured?: boolean;
  delta?: ReactNode;
}

export function KpiCard({ label, value, hint, icon, series, featured, delta }: KpiCardProps) {
  return (
    <div
      role="group"
      aria-label={label}
      className={`@container min-w-0 rounded-lg border p-4 sm:p-5 ${
        featured
          ? "border-accent-soft bg-[linear-gradient(135deg,var(--color-accent-soft),var(--color-sunken)_70%)] shadow-card forced-colors:bg-none"
          : "border-line bg-sunken"
      }`}
    >
      <p className="flex items-center gap-2 text-xs font-semibold tracking-[0.08em] text-muted uppercase">
        <MetricChip icon={icon} series={series} />
        {label}
      </p>
      <p
        // Sized by the card (container query units), so long amounts shrink instead of breaking mid-number.
        className={`mt-2.5 leading-tight font-semibold tracking-tight whitespace-nowrap ${
          featured ? "text-[clamp(1.25rem,9cqi,2.5rem)]" : "text-[clamp(1rem,11cqi,1.75rem)]"
        }`}
      >
        {value}
      </p>
      {hint && <p className="mt-1.5 text-xs text-muted">{hint}</p>}
      {delta}
    </div>
  );
}

// Scrollable content must be reachable with the keyboard, so the named region becomes a tab stop
// while (and only while) its content overflows.
export function ScrollArea({ label, className, children }: { label: string; className: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [scrollable, setScrollable] = useState(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setScrollable(el.scrollWidth > el.clientWidth || el.scrollHeight > el.clientHeight);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    if (el.firstElementChild) observer.observe(el.firstElementChild);
    return () => observer.disconnect();
  }, []);
  return (
    <div
      ref={ref}
      role="region"
      aria-label={label}
      tabIndex={scrollable ? 0 : undefined}
      className={`rounded-lg border border-line ${className}`}
    >
      {children}
    </div>
  );
}

export const selectClass =
  "min-h-11 rounded-md border border-border-strong bg-surface px-3 text-sm font-medium text-fg transition-colors duration-(--duration-fast) hover:border-fg";

const buttonBase =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-md px-4 text-sm font-semibold transition-[background-color,border-color,color,transform] duration-(--duration-fast) ease-out active:scale-[0.98]";

export const buttonClass = {
  primary: `${buttonBase} bg-accent text-on-accent shadow-card hover:bg-accent-ink`,
  secondary: `${buttonBase} border border-border-strong bg-surface text-fg hover:bg-sunken`,
  danger: `${buttonBase} border border-current text-danger hover:bg-surface`,
};

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-xs font-semibold tracking-[0.04em] text-muted">
      {label}
      {children}
    </label>
  );
}
