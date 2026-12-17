import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import type { Country } from "../api/client";
import { useDaysWithData } from "../api/hooks";
import { addDays, addMonths, endOfWeek, isIsoDate, monthEnd, monthGrid, monthStart, startOfWeek } from "../lib/calendar";
import { formatLongDate, formatMonth } from "../lib/format";
import { CalendarIcon, ChevronIcon, DoubleChevronIcon } from "./icons";
import { Popover } from "./Popover";

interface Props {
  label: string;
  value: string;
  onChange: (value: string) => void;
  // The last business date with data: later days cannot be picked.
  max: string;
  // Days without data are marked from this country's daily KPIs.
  country: Country;
}

// WAI-ARIA APG "date picker dialog": a text field that accepts typing (YYYY-MM-DD) and a button that opens
// a modal dialog with a month grid, instead of the browser's own calendar, which CSS cannot style.
export function DatePicker({ label, value, onChange, max, country }: Props) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const close = (returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) button.current?.focus();
  };

  return (
    <div className="relative flex min-w-0 flex-col gap-1.5">
      <label htmlFor={`${id}input`} className="text-xs font-semibold tracking-[0.04em] text-muted">
        {label}
      </label>
      <div className="flex min-h-11 items-center rounded-md border border-border-strong bg-surface transition-colors duration-(--duration-fast) hover:border-fg has-[input:focus-visible]:outline-2 has-[input:focus-visible]:outline-offset-2 has-[input:focus-visible]:outline-focus">
        <input
          id={`${id}input`}
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value.trim())}
          placeholder="YYYY-MM-DD"
          aria-describedby={`${id}hint`}
          autoComplete="off"
          spellCheck={false}
          className="h-11 w-[7.25rem] min-w-0 bg-transparent ps-3 text-sm font-medium text-fg placeholder:text-muted focus-visible:outline-none"
        />
        <button
          ref={button}
          type="button"
          aria-label={`Choose ${label} date`}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => (open ? close(false) : setOpen(true))}
          className="grid size-11 shrink-0 place-items-center rounded-md text-muted hover:text-fg focus-visible:outline-offset-[-4px]"
        >
          <CalendarIcon />
        </button>
      </div>
      <span id={`${id}hint`} className="sr-only">
        Format YYYY-MM-DD
      </span>
      {open && (
        <CalendarDialog
          label={label}
          value={value}
          max={max}
          country={country}
          onPick={(day) => {
            onChange(day);
            close(true);
          }}
          onClose={close}
          anchor={button}
        />
      )}
    </div>
  );
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
// Arrow navigation within a month is instant; the no-data lookup waits until the month settles.
const MONTH_SETTLE_MS = 200;

interface DialogProps {
  label: string;
  value: string;
  max: string;
  country: Country;
  onPick: (day: string) => void;
  onClose: (returnFocus: boolean) => void;
  anchor: React.RefObject<HTMLButtonElement | null>;
}

function CalendarDialog({ label, value, max, country, onPick, onClose, anchor }: DialogProps) {
  const id = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const [focused, setFocused] = useState(() => (isIsoDate(value) && value <= max ? value : max));
  const [message, setMessage] = useState("");
  const fromKeyboard = useRef(true);
  const today = new Date().toISOString().slice(0, 10);
  const month = monthStart(focused);

  // The month whose days-with-data are looked up: follows the visible month once it stops changing.
  const [lookupMonth, setLookupMonth] = useState(month);
  useEffect(() => {
    if (month === lookupMonth) return;
    const timer = setTimeout(() => setLookupMonth(month), MONTH_SETTLE_MS);
    return () => clearTimeout(timer);
  }, [month, lookupMonth]);
  const lookupTo = monthEnd(lookupMonth) < max ? monthEnd(lookupMonth) : max;
  const withData = useDaysWithData(country, lookupMonth, lookupTo, lookupMonth <= max);
  const marks = lookupMonth === month ? withData : null;

  // Keyboard moves carry focus to the new day; the month buttons keep focus where it is.
  useEffect(() => {
    if (fromKeyboard.current) dialog.current?.querySelector<HTMLElement>(`[data-day="${focused}"]`)?.focus();
  }, [focused]);

  // A pointer press outside closes the dialog without pulling focus back.
  useEffect(() => {
    const onPointer = (e: PointerEvent) => {
      const target = e.target as Node;
      if (!dialog.current?.contains(target) && !anchor.current?.contains(target)) onClose(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [anchor, onClose]);

  const move = (day: string, keyboard: boolean) => {
    fromKeyboard.current = keyboard;
    setMessage("");
    setFocused(day);
  };

  const pick = (day: string) => {
    if (day > max) {
      setMessage(`${formatLongDate(day)} is after the latest data (${formatLongDate(max)}) and cannot be chosen.`);
      return;
    }
    onPick(day);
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

  // Modal: Escape closes and returns focus to the button; Tab cycles inside the dialog.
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

  const nav = (labelText: string, delta: number, icon: React.ReactNode) => (
    <button
      type="button"
      aria-label={labelText}
      onClick={() => move(addMonths(focused, delta), false)}
      className="grid size-11 place-items-center rounded-full text-muted hover:bg-sunken hover:text-fg"
    >
      {icon}
    </button>
  );

  return (
    <>
      {/* Phones get a bottom sheet over a scrim; wider screens an anchored popover. */}
      <div aria-hidden className="fixed inset-0 z-30 bg-fg/40 min-[30rem]:hidden" onClick={() => onClose(false)} />
      <Popover
        ref={dialog}
        sheet
        role="dialog"
        aria-modal="true"
        aria-label={`Choose ${label} date`}
        onKeyDown={onDialogKey}
        className="w-[calc(7*2.75rem+1.5rem)] p-3 max-[30rem]:w-auto"
      >
        <div className="mx-auto max-w-[calc(7*2.75rem)]">
          <div className="flex items-center gap-0.5">
            {nav("Previous year", -12, <DoubleChevronIcon direction="left" />)}
            {nav("Previous month", -1, <ChevronIcon direction="left" />)}
            <p id={`${id}month`} aria-live="polite" className="flex-1 text-center text-sm font-semibold">
              {formatMonth(month)}
            </p>
            {nav("Next month", 1, <ChevronIcon direction="right" />)}
            {nav("Next year", 12, <DoubleChevronIcon direction="right" />)}
          </div>
          <table role="grid" aria-labelledby={`${id}month`} aria-describedby={`${id}legend`} onKeyDown={onGridKey} className="mt-1 border-collapse">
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
                        selected={day === value}
                        today={day === today}
                        disabled={day > max}
                        noData={marks !== null && day <= max && !marks.has(day)}
                        onClick={() => {
                          move(day, true);
                          pick(day);
                        }}
                      />
                    ) : (
                      <td key={`blank${d}`} className="size-11" />
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <div id={`${id}legend`} className="mt-2 space-y-1 text-xs text-muted">
            <p className="flex items-center gap-2">
              <span aria-hidden className="hatch h-1.5 w-5 rounded-sm" />
              No sales data on that day
            </p>
            <p>Days after {formatLongDate(max)} are not loaded yet and cannot be chosen.</p>
          </div>
          <p role="status" className="mt-1 min-h-4 text-xs font-medium text-danger">
            {message}
          </p>
        </div>
      </Popover>
    </>
  );
}

interface DayProps {
  day: string;
  focused: boolean;
  selected: boolean;
  today: boolean;
  disabled: boolean;
  noData: boolean;
  onClick: () => void;
}

function DayCell({ day, focused, selected, today, disabled, noData, onClick }: DayProps) {
  const name = [formatLongDate(day), today && "today", noData && "no data", disabled && "not loaded yet"].filter(Boolean).join(", ");
  const tone = selected
    ? "bg-accent font-semibold text-on-accent forced-colors:bg-[Highlight] forced-colors:text-[HighlightText] forced-colors:[forced-color-adjust:none]"
    : disabled
      ? "text-muted line-through decoration-1"
      : "hover:bg-sunken";
  return (
    <td
      role="gridcell"
      data-day={day}
      tabIndex={focused ? 0 : -1}
      aria-label={name}
      aria-selected={selected}
      aria-disabled={disabled || undefined}
      aria-current={today ? "date" : undefined}
      onClick={onClick}
      // The ring goes on the round day, not the square cell.
      className="group p-0 focus-visible:outline-none"
    >
      <span
        className={`relative mx-auto grid size-11 cursor-pointer place-items-center rounded-full text-sm tabular-nums group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-focus ${tone} ${
          today && !selected ? "ring-2 ring-accent ring-inset forced-colors:ring-[CanvasText]" : ""
        }`}
      >
        {Number(day.slice(8))}
        {noData && <span aria-hidden className="hatch absolute inset-x-3 bottom-1.5 h-1 rounded-sm" />}
      </span>
    </td>
  );
}
