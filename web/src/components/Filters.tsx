import { COUNTRIES, type Country, type DateRange } from "../api/client";
import { Field, selectClass } from "./Panel";

interface Props {
  country: Country;
  onCountry: (country: Country) => void;
  range: DateRange;
  onRange: (range: DateRange) => void;
  rangeError: string | null;
}

export function Filters({ country, onCountry, range, onRange, rangeError }: Props) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
      <div className="flex flex-wrap items-end gap-4">
        <Field label="Country">
          <select
            className={selectClass}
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
      </div>
      {rangeError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {rangeError}
        </p>
      )}
    </div>
  );
}
