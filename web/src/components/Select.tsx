import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { CheckIcon, ChevronIcon } from "./icons";
import { Popover } from "./Popover";

export interface SelectOption<V extends string> {
  value: V;
  label: string;
}

export interface SelectGroup<V extends string> {
  label: string;
  options: SelectOption<V>[];
}

interface Props<V extends string> {
  label: string;
  value: V | "";
  onChange: (value: V) => void;
  // Either a flat list or labelled groups (rendered as listbox groups).
  options?: SelectOption<V>[];
  groups?: SelectGroup<V>[];
  placeholder?: string;
  className?: string;
}

const PAGE = 10;
const TYPE_AHEAD_MS = 500;

// WAI-ARIA APG "select-only combobox": focus stays on the combobox, the active option is announced via
// aria-activedescendant, and the browser's own option list (which CSS cannot style) is never used.
export function Select<V extends string>({ label, value, onChange, options, groups, placeholder, className = "" }: Props<V>) {
  const id = useId();
  const [labelId, listId] = [`${id}label`, `${id}list`];
  const optionId = (index: number) => `${id}opt${index}`;
  const flat = groups ? groups.flatMap((g) => g.options) : (options ?? []);
  const selectedIndex = flat.findIndex((o) => o.value === value);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const typed = useRef({ text: "", at: 0 });
  const listRef = useRef<HTMLDivElement>(null);

  // Keep the active option in view while moving through a long list.
  useEffect(() => {
    if (open) document.getElementById(optionId(active))?.scrollIntoView?.({ block: "nearest" });
  });

  const openAt = (index: number) => {
    setActive(Math.max(0, Math.min(index, flat.length - 1)));
    setOpen(true);
  };
  const choose = (index: number) => {
    const option = flat[index];
    if (option && option.value !== value) onChange(option.value);
    setOpen(false);
  };

  // Type-ahead: letters typed in quick succession match the start of a label; repeating one letter cycles.
  const typeAhead = (char: string) => {
    const now = Date.now();
    const text = now - typed.current.at < TYPE_AHEAD_MS ? typed.current.text + char : char;
    typed.current = { text, at: now };
    const from = open ? active : Math.max(selectedIndex, 0);
    const cycle = text.split("").every((c) => c === text[0]);
    const query = (cycle ? text[0]! : text).toLowerCase();
    const order = [...flat.keys()].map((i) => (from + (cycle ? 1 : 0) + i) % flat.length);
    const match = order.find((i) => flat[i]!.label.toLowerCase().startsWith(query));
    if (match !== undefined) openAt(match);
    else if (!open) openAt(from);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const start = Math.max(selectedIndex, 0);
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter" || e.key === " ") openAt(start);
      else if (e.key === "Home") openAt(0);
      else if (e.key === "End") openAt(flat.length - 1);
      else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) typeAhead(e.key);
      else return;
      e.preventDefault();
      return;
    }
    if (e.key === "ArrowDown") setActive(Math.min(active + 1, flat.length - 1));
    else if (e.key === "ArrowUp" && e.altKey) choose(active);
    else if (e.key === "ArrowUp") setActive(Math.max(active - 1, 0));
    else if (e.key === "Home") setActive(0);
    else if (e.key === "End") setActive(flat.length - 1);
    else if (e.key === "PageDown") setActive(Math.min(active + PAGE, flat.length - 1));
    else if (e.key === "PageUp") setActive(Math.max(active - PAGE, 0));
    else if (e.key === "Enter" || e.key === " ") choose(active);
    else if (e.key === "Escape") setOpen(false);
    else if (e.key === "Tab") {
      // APG: Tab accepts the active option and lets focus move on.
      choose(active);
      return;
    } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) typeAhead(e.key);
    else return;
    e.preventDefault();
  };

  const renderOption = (option: SelectOption<V>) => {
    const index = flat.indexOf(option);
    const selected = index === selectedIndex;
    return (
      <div
        key={option.value}
        id={optionId(index)}
        role="option"
        aria-selected={selected}
        // Keep focus on the combobox while the pointer picks an option.
        onMouseDown={(e) => e.preventDefault()}
        onMouseMove={() => index !== active && setActive(index)}
        onClick={() => choose(index)}
        className={`flex min-h-11 cursor-pointer items-center gap-2 rounded-md px-3 text-sm ${
          index === active ? "bg-sunken -outline-offset-1 outline-1 outline-border-strong forced-colors:-outline-offset-2 forced-colors:outline-2 forced-colors:outline-[Highlight]" : ""
        } ${selected ? "font-semibold" : ""}`}
      >
        {/* Selected is a check mark plus weight, never colour alone. */}
        <span className={`grid size-4 shrink-0 place-items-center text-accent-ink ${selected ? "" : "invisible"}`}>
          <CheckIcon />
        </span>
        <span className="truncate">{option.label}</span>
      </div>
    );
  };

  return (
    <div className={`relative flex min-w-0 flex-col gap-1.5 ${className}`}>
      <span id={labelId} className="text-xs font-semibold tracking-[0.04em] text-muted">
        {label}
      </span>
      <div
        role="combobox"
        tabIndex={0}
        aria-labelledby={labelId}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open && flat.length ? optionId(active) : undefined}
        onKeyDown={onKeyDown}
        onClick={() => (open ? setOpen(false) : openAt(Math.max(selectedIndex, 0)))}
        onBlur={() => setOpen(false)}
        className="flex min-h-11 cursor-pointer items-center justify-between gap-2 rounded-md border border-border-strong bg-surface px-3 text-sm font-medium text-fg transition-colors duration-(--duration-fast) select-none hover:border-fg"
      >
        <span className={`truncate ${selectedIndex < 0 ? "text-muted" : ""}`}>
          {flat[selectedIndex]?.label ?? placeholder ?? ""}
        </span>
        <span className={`shrink-0 text-muted transition-transform duration-(--duration-fast) ${open ? "rotate-180" : ""}`}>
          <ChevronIcon />
        </span>
      </div>
      {/* Always in the DOM (hidden while closed) so aria-controls always points at a real listbox. */}
      <Popover hidden={!open} className={`inset-x-0 p-1 ${groups ? "" : "min-w-40"}`}>
        <div
          ref={listRef}
          id={listId}
          role="listbox"
          aria-labelledby={labelId}
          tabIndex={-1}
          className="max-h-[min(18rem,50vh)] overflow-y-auto overscroll-contain"
        >
          {/* Options exist only while open: a closed list is an empty, hidden listbox. */}
          {open && groups
            ? groups.map((group, g) => (
                <div key={group.label} role="group" aria-labelledby={`${id}group${g}`}>
                  <div
                    id={`${id}group${g}`}
                    role="presentation"
                    className="px-3 pt-2 pb-1 text-[0.6875rem] font-semibold tracking-[0.08em] text-muted uppercase"
                  >
                    {group.label}
                  </div>
                  {group.options.map(renderOption)}
                </div>
              ))
            : open && flat.map(renderOption)}
        </div>
      </Popover>
    </div>
  );
}
