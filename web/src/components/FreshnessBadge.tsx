import { useFreshness } from "../api/hooks";
import { formatLoadedAt } from "../lib/format";
import { QueryBoundary, Skeleton } from "./QueryBoundary";

export function FreshnessBadge() {
  const query = useFreshness();
  return (
    <QueryBoundary
      query={query}
      loadingLabel="Loading data freshness"
      skeleton={<Skeleton className="h-9 w-64" />}
    >
      {({ last_business_date, loaded_at }) => (
        <div
          role="region"
          aria-label="Data freshness"
          className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-full border border-line bg-surface px-4 py-2 text-sm"
        >
          <span className="flex items-center gap-2">
            <span aria-hidden className="size-2 rounded-full bg-ok" />
            <span>Data up to {last_business_date}</span>
          </span>
          <span className="text-muted">Loaded {formatLoadedAt(loaded_at)}</span>
        </div>
      )}
    </QueryBoundary>
  );
}
