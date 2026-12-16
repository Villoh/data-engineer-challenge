// The API answers 503 on /v1/meta/freshness until the first load: this is expected, not a failure.
export function NoDataYet({ onCheckAgain }: { onCheckAgain: () => void }) {
  return (
    <section className="rounded-2xl border border-dashed border-line bg-surface px-6 py-16 text-center">
      <h2 className="text-lg font-semibold tracking-tight">No data yet</h2>
      <p className="mx-auto mt-2 max-w-md text-sm text-muted">
        The first load has not finished. The dashboard fills in as soon as the warehouse has data.
      </p>
      <button
        type="button"
        onClick={onCheckAgain}
        className="mt-6 rounded-lg border border-line px-4 py-2 text-sm font-medium hover:bg-page"
      >
        Check again
      </button>
    </section>
  );
}
