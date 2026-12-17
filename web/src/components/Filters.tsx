import { COUNTRIES, type Country, type DateRange } from "../api/client";
import { rangeDays } from "../lib/dates";
import { Chip, Field, selectClass } from "./Panel";

interface Props {
  country: Country;
  onCountry: (country: Country) => void;
  range: DateRange;
  onRange: (range: DateRange) => void;
  rangeError: string | null;
}

// A compact toolbar that stays in view while the panels it drives scroll under it. Not sticky on
// phones or short viewports (zoomed in, landscape), where it would cover most of the content.
export function Filters({ country, onCountry, range, onRange, rangeError }: Props) {
  return (
    <div
      role="group"
      aria-label="Filters"
      className="reveal top-3 z-20 rounded-xl [--reveal-index:1] border border-line bg-surface/92 p-3 shadow-raised backdrop-blur-md sm:px-4 sm:[@media(min-height:40rem)]:sticky"
    >
      <div className="flex flex-wrap items-end gap-x-3 gap-y-3">
        <Field label="Country">
          <select
            className={`${selectClass} w-24`}
            value={country}
            onChange={(e) => onCountry(e.target.value as Country)}
          >
            {COUNTRIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </Field>
        <Field label="From">
          <input
            type="date"
            className={selectClass}
            value={range.from}
            onChange={(e) => onRange({ ...range, from: e.target.value })}
          />
        </Field>
        <Field label="To">
          <input
            type="date"
            className={selectClass}
            value={range.to}
            onChange={(e) => onRange({ ...range, to: e.target.value })}
          />
        </Field>
        {!rangeError && (
          <p className="flex min-h-11 items-center gap-2 text-xs font-semibold tracking-[0.04em] text-muted sm:ms-auto">
            Period <Chip tone="accent">{rangeDays(range)} days</Chip>
          </p>
        )}
      </div>
      {rangeError && (
        <p role="alert" className="mt-3 text-sm font-medium text-danger">
          {rangeError}
        </p>
      )}
    </div>
  );
}
