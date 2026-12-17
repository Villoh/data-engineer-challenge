import type { UseQueryResult } from "@tanstack/react-query";
import { useContext, useEffect, useRef, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { AlertIcon, EmptyChartIcon, RetryIcon } from "./icons";
import { buttonClass, PanelContext } from "./Panel";

export function Skeleton({ className }: { className: string }) {
  return <div aria-hidden className={`skeleton rounded-md bg-skeleton ${className}`} />;
}

// Skeletons copy the geometry of what they stand for (same grid, heights and row count), so the
// content replaces them without moving the page.
export function KpiGridSkeleton({ cards, layout, featuredFirst = false }: { cards: number; layout: string; featuredFirst?: boolean }) {
  return (
    <div className={layout}>
      {Array.from({ length: cards }, (_, i) => (
        <div key={i} className="@container rounded-lg border border-line bg-sunken p-4 sm:p-5">
          <Skeleton className="h-4 w-20" />
          {/* Same font size and line height as the value it stands for. */}
          <Skeleton
            className={`mt-2.5 h-[1.25em] w-3/4 ${
              featuredFirst && i === 0 ? "text-[clamp(1.25rem,9cqi,2.5rem)]" : "text-[clamp(1rem,11cqi,1.75rem)]"
            }`}
          />
          <Skeleton className="mt-1.5 h-4 w-28" />
        </div>
      ))}
    </div>
  );
}

export function ChartSkeleton() {
  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-3">
        <Skeleton className="h-5 w-36" />
        <Skeleton className="h-4 w-24" />
      </div>
      <Skeleton className="h-(--chart-height)" />
    </div>
  );
}

export function TableSkeleton({ rows }: { rows: number }) {
  return (
    <div className="overflow-hidden rounded-lg border border-line">
      <div className="h-10 border-b border-line bg-sunken" />
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex h-11 items-center gap-6 border-b border-line px-3 last:border-0">
          <Skeleton className="h-3.5 w-24" />
          <Skeleton className="ms-auto h-3.5 w-20" />
          <Skeleton className="h-3.5 w-16" />
        </div>
      ))}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const [title, detail] = error instanceof ApiError ? [error.title, error.detail] : ["Request failed", error.message];
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border border-danger/40 bg-danger-soft px-4 py-4 text-danger sm:px-5"
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-surface">
        <AlertIcon />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{title}</p>
        {detail && <p className="text-sm [overflow-wrap:anywhere]">{detail}</p>}
      </div>
      <button type="button" onClick={onRetry} className={buttonClass.danger}>
        <RetryIcon />
        Retry
      </button>
    </div>
  );
}

export function EmptyState({ message, icon = <EmptyChartIcon /> }: { message: string; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border-strong/60 px-4 py-12 text-center">
      <span className="grid size-14 place-items-center rounded-full bg-sunken text-muted">{icon}</span>
      <p className="max-w-sm text-sm text-muted">{message}</p>
    </div>
  );
}

interface Props<T> {
  query: UseQueryResult<T, Error>;
  loadingLabel: string;
  skeleton?: ReactNode;
  isEmpty?: (data: T) => boolean;
  emptyMessage?: string;
  children: (data: T) => ReactNode;
}

// The one place that decides between loading, error, empty and data for a query.
export function QueryBoundary<T>({ query, loadingLabel, skeleton, isEmpty, emptyMessage = "", children }: Props<T>) {
  const panel = useContext(PanelContext);
  const retried = useRef(false);
  // The Retry button disappears with the error; send focus to the panel heading instead of <body>.
  useEffect(() => {
    if (retried.current && query.isSuccess) {
      retried.current = false;
      panel?.focusHeading();
    }
  }, [panel, query.isSuccess]);

  if (query.isPending) {
    return (
      <div role="status" aria-live="polite" aria-busy="true" aria-label={loadingLabel}>
        {skeleton ?? <Skeleton className="h-40" />}
      </div>
    );
  }
  if (query.isError) {
    const retry = () => {
      retried.current = true;
      query.refetch();
    };
    return <ErrorState error={query.error} onRetry={retry} />;
  }
  if (isEmpty?.(query.data)) return <EmptyState message={emptyMessage} />;
  return <div className="fade-in">{children(query.data)}</div>;
}
