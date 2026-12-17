import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type KeyboardEvent, type ReactNode } from "react";
import type { Country, DateRange } from "../api/client";
import { useDaysWithData } from "../api/hooks";
import { addDays, addMonths, endOfWeek, isIsoDate, monthEnd, monthGrid, monthStart, startOfWeek } from "../lib/calendar";
import { openDraft, pickDay, rangeDays, type Edge } from "../lib/dates";
import { formatDate, formatLongDate, formatMonth } from "../lib/format";
import { useAnnounce } from "./Announcer";
import { CalendarIcon, ChevronIcon, DoubleChevronIcon } from "./icons";
import { Popover } from "./Popover";

interface Props {
  // The fields as typed: may be incomplete or invalid.
  range: DateRange;
  onRange: (range: DateRange) => void;
  // The last business date with data: later days cannot be picked.
  max: string;
  // Days without data are marked from this country's daily KPIs.
  country: Country;
}

const FIELDS = [
  { edge: "start", key: "from", label: "From" },
  { edge: "end", key: "to", label: "To" },
] as const;

const summary = ({ from, to }: DateRange) => `From ${formatDate(from)} to ${formatDate(to)}, ${rangeDays({ from, to })} days`;

// Two typed ISO fields (From, To) that open one shared range calendar: the WAI-ARIA APG "date picker
// dialog" with a range on top, like travel sites. The browser's own calendar cannot be styled.
export function DateRangePicker({ range, onRange, max, country }: Props) {
  const id = useId();
  const announce = useAnnounce();
  const [open, setOpen] = useState<Edge | null>(null);
  const buttons = useRef<Partial<Record<Edge, HTMLButtonElement | null>>>({});
  const close = (returnFocus: boolean) => {
    if (returnFocus && open) buttons.current[open]?.focus();
    setOpen(null);
  };

  return (
    <div className="relative flex min-w-0 flex-wrap items-end gap-3">
      {FIELDS.map(({ edge, key, label }) => (
        <div key={edge} className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor={`${id}${edge}`} className="text-xs font-semibold tracking-[0.04em] text-muted">
            {label}
          </label>
          <div className="flex min-h-11 items-center rounded-md border border-border-strong bg-surface transition-colors duration-(--duration-fast) hover:border-fg has-[input:focus-visible]:outline-2 has-[input:focus-visible]:outline-offset-2 has-[input:focus-visible]:outline-focus">
            <input
              id={`${id}${edge}`}
              type="text"
              value={range[key]}
              onChange={(e) => onRange({ ...range, [key]: e.target.value.trim() })}
              placeholder="YYYY-MM-DD"
              aria-describedby={`${id}hint`}
              autoComplete="off"
              spellCheck={false}
              className="h-11 w-[7.25rem] min-w-0 bg-transparent ps-3 text-sm font-medium text-fg placeholder:text-muted focus-visible:outline-none"
            />
            <button
              ref={(el) => {
                buttons.current[edge] = el;
              }}
              type="button"
              data-range-trigger
              aria-label={`Choose ${edge} date`}
              aria-haspopup="dialog"
              aria-expanded={open === edge}
              onClick={() => setOpen(open === edge ? null : edge)}
              className="grid size-11 shrink-0 place-items-center rounded-md text-muted hover:text-fg focus-visible:outline-offset-[-4px]"
            >
              <CalendarIcon />
            </button>
          </div>
        </div>
      ))}
      <span id={`${id}hint`} className="sr-only">
        Format YYYY-MM-DD
      </span>
      {open && (
        <RangeDialog
          // Switching field restarts the dialog on that end.
          key={open}
          range={range}
          edge={open}
          max={max}
          country={country}
          onDone={(picked) => {
            onRange(picked);
            announce(summary(picked));
            close(true);
          }}
          onClose={close}
        />
      )}
    </div>
  );
}

function useMedia(query: string) {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const media = window.matchMedia?.(query);
      media?.addEventListener("change", onChange);
      return () => media?.removeEventListener("change", onChange);
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => window.matchMedia?.(query).matches ?? false, () => false);
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
// Arrow navigation is instant; the no-data lookup waits until the visible months settle.
const MONTH_SETTLE_MS = 200;

// The first visible month, moved only as far as needed to keep `day` in view.
function fit(view: string, day: string, months: number) {
  const month = monthStart(day);
  if (month < view) return month;
  return month > addMonths(view, months - 1) ? addMonths(month, 1 - months) : view;
}

interface DialogProps {
  range: DateRange;
  edge: Edge;
  max: string;
  country: Country;
  onDone: (range: DateRange) => void;
  onClose: (returnFocus: boolean) => void;
}

function RangeDialog({ range, edge, max, country, onDone, onClose }: DialogProps) {
  const id = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const months = useMedia("(min-width: 48rem)") ? 2 : 1;
  // On the bottom sheet, closing on the second tap would hide the result at once: a Done button confirms.
  const sheet = useMedia("(width < 30rem)");
  const [draft, setDraft] = useState(() => openDraft(range, edge));
  const [focused, setFocused] = useState(() => {
    const typed = range[edge === "start" ? "from" : "to"];
    return isIsoDate(typed) && typed <= max ? typed : max;
  });
  const [view, setView] = useState(() => {
    const month = monthStart(focused);
    const previous = addMonths(month, -1);
    // Two months: show the other end, or the month before, rather than a month that is all in the future.
    const back = months === 2 && ((draft.from && monthStart(draft.from) === previous) || addMonths(month, 1) > max);
    return back ? previous : month;
  });
  const [hover, setHover] = useState<string | null>(null);
  const [message, setMessage] = useState({ text: "", error: false });
  const fromKeyboard = useRef(true);
  const today = new Date().toISOString().slice(0, 10);
  const first = fit(view, focused, months);
  const shown = Array.from({ length: months }, (_, i) => addMonths(first, i));
  const last = monthEnd(shown.at(-1)!);

  // The days-with-data lookup follows the visible months once they stop changing.
  const [lookup, setLookup] = useState({ from: first, to: last });
  const settled = lookup.from === first && lookup.to === last;
  useEffect(() => {
    if (settled) return;
    const timer = setTimeout(() => setLookup({ from: first, to: last }), MONTH_SETTLE_MS);
    return () => clearTimeout(timer);
  }, [first, last, settled]);
  const withData = useDaysWithData(country, lookup.from, lookup.to < max ? lookup.to : max, lookup.from <= max);
  const marks = settled ? withData : null;

  // Keyboard moves carry focus to the new day; the month buttons keep focus where it is.
  useEffect(() => {
    if (fromKeyboard.current) dialog.current?.querySelector<HTMLElement>(`[data-day="${focused}"]`)?.focus();
  }, [focused]);

  // A pointer press outside (but not on a field button) closes the dialog without pulling focus back.
  useEffect(() => {
    const onPointer = (e: PointerEvent) => {
      const target = e.target as Element;
      if (!dialog.current?.contains(target) && !target.closest("[data-range-trigger]")) onClose(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [onClose]);

  const move = (day: string, keyboard: boolean) => {
    fromKeyboard.current = keyboard;
    setFocused(day);
    setView(fit(first, day, months));
  };

  const pick = (day: string) => {
    const next = pickDay(draft, day, max);
    if (!next) {
      setMessage({ text: `${formatLongDate(day)} is after the latest data (${formatLongDate(max)}) and cannot be chosen.`, error: true });
      return;
    }
    setDraft(next);
    if (!next.to) setMessage({ text: `Start ${formatDate(day)}. Choose the end date.`, error: false });
    else if (sheet) setMessage({ text: summary(next as DateRange), error: false });
    else onDone(next as DateRange);
  };

  const onGridKey = (e: KeyboardEvent<HTMLTableElement>) => {
    const target = {
      ArrowLeft: addDays(focused, -1),
      ArrowRight: addDays(focused, 1),
      ArrowUp: addDays(focused, -7),
      ArrowDown: addDays(focused, 7),
      Home: startOfWeek(focused),
      End: endOfWeek(focused),
      PageUp: addMonths(focused, e.shiftKey ? -12 : -1),
      PageDown: addMonths(focused, e.shiftKey ? 12 : 1),
    }[e.key];
    if (target) move(target, true);
    else if (e.key === "Enter" || e.key === " ") pick(focused);
    else return;
    e.preventDefault();
  };

  // Modal: Escape cancels (the fields never changed) and returns focus; Tab cycles inside the dialog.
  const onDialogKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose(true);
    } else if (e.key === "Tab") {
      const stops = [...(dialog.current?.querySelectorAll<HTMLElement>('button, [tabindex="0"]') ?? [])];
      const index = stops.indexOf(document.activeElement as HTMLElement);
      const next = e.shiftKey ? (index <= 0 ? stops.length - 1 : index - 1) : (index + 1) % stops.length;
      e.preventDefault();
      stops[next]?.focus();
    }
  };

  // The band: the chosen range, or while the end is pending, the start to the hovered or focused day.
  const pending = draft.editing === "end" && draft.from !== null;
  const tail = pending ? [hover ?? focused, max].sort()[0]! : draft.to;
  const [lo, hi] = draft.from && tail ? [draft.from, tail].sort() : [null, null];

  const nav = (label: string, delta: number, icon: ReactNode) => (
    <button
      type="button"
      aria-label={label}
      onClick={() => move(addMonths(focused, delta), false)}
      className="pointer-events-auto grid size-11 place-items-center rounded-full text-muted hover:bg-sunken hover:text-fg"
    >
      {icon}
    </button>
  );

  return (
    <>
      {/* Phones get a bottom sheet over a scrim; wider screens an anchored popover. */}
      <div aria-hidden className="fixed inset-0 z-30 bg-fg/40 min-[30rem]:hidden" onClick={() => onClose(false)} />
      <Popover ref={dialog} sheet role="dialog" aria-modal="true" aria-labelledby={`${id}title`} onKeyDown={onDialogKey} className="w-max p-3 max-[30rem]:w-auto">
        {/* Days are 44 px; on the narrowest phones 42 px, so a week fits 320 px without scrolling sideways. */}
        <div className="mx-auto w-[calc(7*var(--day))] [--day:2.75rem] max-[22rem]:[--day:2.625rem] min-[48rem]:w-[calc(14*var(--day)+1.5rem)]">
          <h2 id={`${id}title`} className="px-1 text-xs font-semibold tracking-[0.04em] text-muted">
            {draft.editing === "start" ? "Choose start date" : "Choose end date"}
          </h2>
          <div className="relative">
            {/* First in the DOM so Tab meets them before the days; drawn over the month titles. */}
            <div className="pointer-events-none absolute inset-x-0 top-0 flex justify-between">
              <div className="flex">
                {nav("Previous year", -12, <DoubleChevronIcon direction="left" />)}
                {nav("Previous month", -1, <ChevronIcon direction="left" />)}
              </div>
              <div className="flex">
                {nav("Next month", 1, <ChevronIcon direction="right" />)}
                {nav("Next year", 12, <DoubleChevronIcon direction="right" />)}
              </div>
            </div>
            <div className="flex gap-6" onPointerLeave={() => setHover(null)}>
              {shown.map((month) => (
                <div key={month}>
                  <p id={`${id}${month}`} aria-live="polite" className="flex h-11 items-center justify-center text-sm font-semibold">
                    {formatMonth(month)}
                  </p>
                  <table role="grid" aria-labelledby={`${id}${month}`} aria-describedby={`${id}legend`} onKeyDown={onGridKey} className="border-collapse">
                    <thead>
                      <tr>
                        {WEEKDAYS.map((day) => (
                          <th key={day} scope="col" abbr={day} className="h-8 text-[0.6875rem] font-semibold text-muted">
                            {day.slice(0, 2)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {monthGrid(month).map((week, w) => (
                        <tr key={w}>
                          {week.map((day, d) =>
                            day ? (
                              <DayCell
                                key={day}
                                day={day}
                                focused={day === focused}
                                today={day === today}
                                disabled={day > max}
                                noData={marks !== null && day <= max && !marks.has(day)}
                                edge={day === draft.from ? "start" : day === draft.to ? "end" : null}
                                inRange={!!draft.from && !!draft.to && day > draft.from && day < draft.to}
                                filled={day === draft.from || (day === draft.to && (!pending || tail === draft.to))}
                                pendingEnd={pending && day === tail && day !== draft.from && day !== draft.to}
                                band={lo && hi && lo !== hi && day >= lo && day <= hi ? (day === lo ? "start" : day === hi ? "end" : "in") : null}
                                rowStart={d === 0 || day === month}
                                rowEnd={d === 6 || day === monthEnd(month)}
                                onHover={() => setHover(day <= max ? day : null)}
                                onClick={() => {
                                  move(day, true);
                                  pick(day);
                                }}
                              />
                            ) : (
                              <td key={`blank${d}`} className="size-(--day)" />
                            ),
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
            </div>
          </div>
          <div id={`${id}legend`} className="mt-2 space-y-1 text-xs text-muted">
            <p className="flex items-center gap-2">
              <span aria-hidden className="hatch h-1.5 w-5 rounded-sm" />
              No sales data on that day
            </p>
            <p>Days after {formatLongDate(max)} are not loaded yet and cannot be chosen.</p>
          </div>
          <div className="mt-2 flex items-center gap-3">
            <p role="status" className={`min-h-4 flex-1 text-xs font-medium ${message.error ? "text-danger" : "text-fg"}`}>
              {message.text}
            </p>
            {sheet && draft.to && (
              <button
                type="button"
                onClick={() => onDone(draft as DateRange)}
                className="min-h-11 rounded-md bg-accent px-5 text-sm font-semibold text-on-accent hover:bg-accent-ink"
              >
                Done
              </button>
            )}
          </div>
        </div>
      </Popover>
    </>
  );
}

interface DayProps {
  day: string;
  focused: boolean;
  today: boolean;
  disabled: boolean;
  noData: boolean;
  // What the day is in the chosen range (named and aria-selected).
  edge: "start" | "end" | null;
  inRange: boolean;
  // What is drawn: filled circle for a chosen end, dashed ring for the pending end, and the band.
  filled: boolean;
  pendingEnd: boolean;
  band: "start" | "in" | "end" | null;
  rowStart: boolean;
  rowEnd: boolean;
  onHover: () => void;
  onClick: () => void;
}

function DayCell({ day, focused, today, disabled, noData, edge, inRange, filled, pendingEnd, band, rowStart, rowEnd, onHover, onClick }: DayProps) {
  const name = [
    formatLongDate(day),
    edge === "start" && "start of range",
    edge === "end" && "end of range",
    inRange && "in range",
    today && "today",
    noData && "no data",
    disabled && "not loaded yet",
  ]
    .filter(Boolean)
    .join(", ");
  // The band joins the cells of a row; an end cell carries half of it, row edges round it off.
  const bandPlace =
    band === "start" ? !rowEnd && "start-1/2 end-0"
    : band === "end" ? !rowStart && "start-0 end-1/2"
    : band === "in" && `inset-x-0 ${rowStart ? "rounded-s-full" : ""} ${rowEnd ? "rounded-e-full" : ""}`;
  const tone = filled
    ? "bg-accent font-semibold text-on-accent forced-colors:bg-[Highlight] forced-colors:text-[HighlightText] forced-colors:[forced-color-adjust:none]"
    : disabled
      ? "text-muted line-through decoration-1"
      : band
        ? "hover:bg-surface/60"
        : "hover:bg-sunken";
  return (
    <td
      role="gridcell"
      data-day={day}
      tabIndex={focused ? 0 : -1}
      aria-label={name}
      aria-selected={!!edge || inRange}
      aria-disabled={disabled || undefined}
      aria-current={today ? "date" : undefined}
      onClick={onClick}
      onPointerEnter={onHover}
      // The ring goes on the round day, not the square cell.
      className="group relative p-0 focus-visible:outline-none"
    >
      {bandPlace && (
        <span
          aria-hidden
          className={`absolute inset-y-0.5 bg-accent-soft contrast-more:border-y contrast-more:border-accent forced-colors:border-y-2 forced-colors:border-[Highlight] ${bandPlace}`}
        />
      )}
      <span
        className={`relative mx-auto grid size-(--day) cursor-pointer place-items-center rounded-full text-sm tabular-nums group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-focus ${tone} ${
          today && !filled ? "ring-2 ring-accent ring-inset forced-colors:ring-[CanvasText]" : ""
        } ${pendingEnd ? "border-2 border-dashed border-accent forced-colors:border-[Highlight]" : ""}`}
      >
        {Number(day.slice(8))}
        {noData && (
          <span
            aria-hidden
            // On a filled circle or the band the hatch changes colour to keep 3:1 against what is behind it.
            className={`hatch absolute inset-x-3 bottom-1.5 h-1 rounded-sm ${filled ? "[--color-border-strong:var(--color-on-accent)]" : band ? "[--color-border-strong:var(--color-muted)]" : ""}`}
          />
        )}
      </span>
    </td>
  );
}
