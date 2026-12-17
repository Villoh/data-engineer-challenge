import { useFreshness } from "../api/hooks";
import { formatLoadedAt } from "../lib/format";
import { QueryBoundary, Skeleton } from "./QueryBoundary";

export function FreshnessBadge() {
  const query = useFreshness();
  return (
    <QueryBoundary
      query={query}
      loadingLabel="Loading data freshness"
      skeleton={<Skeleton className="h-11 w-[28rem] max-w-full rounded-full" />}
    >
      {({ last_business_date, loaded_at }) => (
        <div
          role="region"
          aria-label="Data freshness"
          className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-0.5 rounded-full border border-line bg-surface px-4 py-1.5 text-sm shadow-card"
        >
          <span className="flex items-center gap-2 font-medium">
            <span aria-hidden className="size-2.5 rounded-full bg-ok forced-colors:bg-[CanvasText] forced-colors:[forced-color-adjust:none]" />
            <span>Data up to {last_business_date}</span>
          </span>
          <span className="text-muted">Loaded {formatLoadedAt(loaded_at)}</span>
        </div>
      )}
    </QueryBoundary>
  );
}
