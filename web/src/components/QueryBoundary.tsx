import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ApiError } from "../api/client";

export function Skeleton({ className }: { className: string }) {
  return <div className={`animate-pulse rounded-lg bg-skeleton ${className}`} />;
}

export function KpiSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </div>
      <Skeleton className="h-56" />
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const [title, detail] = error instanceof ApiError ? [error.title, error.detail] : ["Request failed", error.message];
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-danger-soft px-4 py-3 text-danger"
    >
      <div>
        <p className="font-medium">{title}</p>
        {detail && <p className="text-sm opacity-90">{detail}</p>}
      </div>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-lg border border-current px-3 py-1.5 text-sm font-medium hover:bg-surface/50"
      >
        Retry
      </button>
    </div>
  );
}

export function EmptyState({ message }: { message: string }) {
  return (
    <p className="rounded-xl border border-dashed border-line px-4 py-10 text-center text-sm text-muted">{message}</p>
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
  if (query.isPending) {
    return (
      <div role="status" aria-live="polite" aria-busy="true" aria-label={loadingLabel}>
        {skeleton ?? <Skeleton className="h-40" />}
      </div>
    );
  }
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  if (isEmpty?.(query.data)) return <EmptyState message={emptyMessage} />;
  return children(query.data);
}
