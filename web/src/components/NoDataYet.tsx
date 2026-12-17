import { ClockIcon } from "./icons";
import { buttonClass } from "./Panel";

// The API answers 503 on /v1/meta/freshness until the first load: this is expected, not a failure.
export function NoDataYet({ onCheckAgain }: { onCheckAgain: () => void }) {
  return (
    <section className="flex flex-col items-center rounded-xl border border-dashed border-border-strong/60 bg-surface px-6 py-16 text-center shadow-card sm:py-24">
      <span className="grid size-16 place-items-center rounded-full bg-accent-soft text-accent-ink">
        <ClockIcon />
      </span>
      <h2 className="mt-5 font-display text-3xl">No data yet</h2>
      <p className="mx-auto mt-2 max-w-md text-sm text-muted">
        The first load has not finished. The dashboard fills in as soon as the warehouse has data.
      </p>
      <button type="button" onClick={onCheckAgain} className={`${buttonClass.primary} mt-7`}>
        Check again
      </button>
    </section>
  );
}
