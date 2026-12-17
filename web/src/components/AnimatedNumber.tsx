import { useEffect, useRef, useState } from "react";
import { COUNT_UP_CHANGE_MS, COUNT_UP_FIRST_MS, useReducedMotion } from "../motion";

export { COUNT_UP_CHANGE_MS, COUNT_UP_FIRST_MS };

const easeOut = (t: number) => 1 - (1 - t) ** 3;

// The number to draw for `value`: counts up from zero on the first value, moves briefly from the old
// to the new one when it changes, stays put when a refresh brings the same value, and jumps straight
// to the value under reduced motion (nothing is scheduled then).
export function useCountUp(value: number) {
  const reduced = useReducedMotion();
  const [display, setDisplay] = useState(() => (reduced ? value : 0));
  const shown = useRef(display);
  const target = useRef<number | null>(null);

  useEffect(() => {
    if (reduced) {
      shown.current = value;
      target.current = value;
      return;
    }
    if (target.current === value) return;
    const previous = target.current;
    const from = previous === null ? 0 : shown.current;
    const duration = previous === null ? COUNT_UP_FIRST_MS : COUNT_UP_CHANGE_MS;
    target.current = value;
    const start = performance.now();
    let done = false;
    let frame = requestAnimationFrame(function tick(now) {
      const t = Math.min(Math.max((now - start) / duration, 0), 1);
      const next = t === 1 ? value : from + (value - from) * easeOut(t);
      shown.current = next;
      setDisplay(next);
      if (t < 1) frame = requestAnimationFrame(tick);
      else done = true;
    });
    return () => {
      cancelAnimationFrame(frame);
      // Interrupted (unmount, or StrictMode's double effect): let the next run animate again.
      if (!done) target.current = previous;
    };
  }, [reduced, value]);

  return reduced ? value : display;
}

// The final figure is in the accessible text from the first frame; the moving copy is aria-hidden, and
// its box is sized by the final figure (an invisible ::before), so counting never resizes the card.
export function AnimatedNumber({ value, format }: { value: number; format: (value: number) => string }) {
  const shown = useCountUp(value);
  const final = format(value);
  const moving = format(shown);
  return (
    <>
      <span className="sr-only">{final}</span>
      {moving === final ? (
        <span aria-hidden="true">{final}</span>
      ) : (
        <span
          aria-hidden="true"
          data-final={final}
          className="inline-grid justify-items-start [contain:layout] before:invisible before:col-start-1 before:row-start-1 before:content-[attr(data-final)]"
        >
          <span aria-hidden="true" className="col-start-1 row-start-1">
            {moving}
          </span>
        </span>
      )}
    </>
  );
}
