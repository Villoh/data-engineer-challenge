import { useLayoutEffect, useRef, useState, type HTMLAttributes, type Ref } from "react";

const MARGIN = 8;

interface Props extends HTMLAttributes<HTMLDivElement> {
  ref?: Ref<HTMLDivElement>;
  // Below this width the popover becomes a bottom sheet (CSS decides, the clamp below then stands down).
  sheet?: boolean;
}

// A popover anchored under its relatively positioned parent. It opens below, flips above when there is
// no room below but there is above, and slides sideways so it never leaves the viewport. The entrance is
// a CSS @starting-style transition, so the global reduced-motion rule turns it off.
export function Popover({ ref, sheet = false, hidden, className = "", style, children, ...props }: Props) {
  const own = useRef<HTMLDivElement | null>(null);
  const [place, setPlace] = useState({ dx: 0, up: false });

  useLayoutEffect(() => {
    const el = own.current;
    if (hidden || !el || getComputedStyle(el).position !== "absolute") return;
    const box = el.getBoundingClientRect();
    const anchor = el.parentElement?.getBoundingClientRect();
    const dx = Math.max(MARGIN - box.left, Math.min(0, window.innerWidth - MARGIN - box.right));
    const up = box.bottom > window.innerHeight - MARGIN && !!anchor && anchor.top - box.height - MARGIN > MARGIN;
    setPlace({ dx, up });
  }, [hidden]);

  const setRef = (el: HTMLDivElement | null) => {
    own.current = el;
    if (typeof ref === "function") ref(el);
    else if (ref) ref.current = el;
  };

  const position = place.up ? "bottom-full mb-1.5" : "top-full mt-1.5";
  const sheetClasses = sheet
    ? "max-[30rem]:fixed max-[30rem]:inset-x-0 max-[30rem]:top-auto max-[30rem]:bottom-0 max-[30rem]:mt-0 max-[30rem]:rounded-b-none max-[30rem]:translate-x-0 max-[30rem]:max-h-dvh max-[30rem]:overflow-y-auto"
    : "";
  return (
    <div
      ref={setRef}
      hidden={hidden}
      style={{ ...style, translate: place.dx ? `${place.dx}px 0` : undefined }}
      className={`absolute start-0 z-40 rounded-lg border border-line bg-surface shadow-raised transition-[opacity,transform] duration-(--duration-fast) ease-out starting:-translate-y-1 starting:opacity-0 ${position} ${sheetClasses} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
