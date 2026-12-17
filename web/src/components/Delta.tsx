import { formatChange } from "../lib/format";

interface Props {
  ratio: number;
  days: number;
  // Returns going up is bad news; the colour follows, the sign and arrow say it without colour.
  upIsGood: boolean;
  // Id of the note explaining why the change is provisional, when it is.
  provisionalNoteId?: string;
}

export function Delta({ ratio, days, upIsGood, provisionalNoteId }: Props) {
  const direction = ratio > 0 ? "up" : ratio < 0 ? "down" : "unchanged";
  const tone = ratio === 0 ? "text-muted" : ratio > 0 === upIsGood ? "text-ok-ink" : "text-danger";
  return (
    <p className="mt-2.5 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs">
      <span className={`inline-flex items-center gap-0.5 font-semibold ${tone}`}>
        <svg aria-hidden viewBox="0 0 12 12" width="12" height="12" className={ratio < 0 ? "rotate-180" : ""}>
          {ratio === 0 ? (
            <path d="M2 6h8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          ) : (
            <path d="M6 2.5 10 8H2Z" fill="currentColor" />
          )}
        </svg>
        {/* The signed figure is read as "dash 1.9": screen readers get the direction as a word. */}
        <span className="sr-only">{ratio === 0 ? direction : `${direction} ${formatChange(Math.abs(ratio)).replace(/^\+/, "")}`}</span>
        <span aria-hidden="true">{formatChange(ratio)}</span>
      </span>{" "}
      <span className="text-muted">vs previous {days} days</span>
      {provisionalNoteId && (
        <>
          {" "}
          <span
            aria-describedby={provisionalNoteId}
            className="rounded-sm border border-dashed border-border-strong px-1.5 font-medium text-muted"
          >
            Provisional
          </span>
        </>
      )}
    </p>
  );
}
