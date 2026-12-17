import { COUNTRIES, type Country, type DateRange } from "../api/client";
import { rangeDays } from "../lib/dates";
import { DatePicker } from "./DatePicker";
import { Chip } from "./Panel";
import { Select } from "./Select";

interface Props {
  country: Country;
  onCountry: (country: Country) => void;
  range: DateRange;
  onRange: (range: DateRange) => void;
  rangeError: string | null;
  lastBusinessDate: string;
}

// A compact toolbar that stays in view while the panels it drives scroll under it. Not sticky on
// phones or short viewports (zoomed in, landscape), where it would cover most of the content. The blur
// only comes with stickiness: backdrop-filter makes a containing block for fixed children, which would
// trap the date picker's bottom sheet inside the toolbar on phones.
export function Filters({ country, onCountry, range, onRange, rangeError, lastBusinessDate }: Props) {
  return (
    <div
      role="group"
      aria-label="Filters"
      className="reveal top-3 z-20 rounded-xl [--reveal-index:1] border border-line bg-surface/92 p-3 shadow-raised sm:px-4 sm:backdrop-blur-md sm:[@media(min-height:40rem)]:sticky"
    >
      <div className="flex flex-wrap items-end gap-x-3 gap-y-3">
        <Select
          label="Country"
          value={country}
          onChange={onCountry}
          options={COUNTRIES.map((c) => ({ value: c, label: c }))}
          className="w-24"
        />
        <DatePicker
          label="From"
          value={range.from}
          onChange={(from) => onRange({ ...range, from })}
          max={lastBusinessDate}
          country={country}
        />
        <DatePicker
          label="To"
          value={range.to}
          onChange={(to) => onRange({ ...range, to })}
          max={lastBusinessDate}
          country={country}
        />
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
