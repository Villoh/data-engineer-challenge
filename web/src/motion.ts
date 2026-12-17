import { useSyncExternalStore } from "react";

// Count-up durations. CSS durations live in styles/tokens.css (--duration-*); these two are the JS side.
export const COUNT_UP_FIRST_MS = 900;
export const COUNT_UP_CHANGE_MS = 400;

const QUERY = "(prefers-reduced-motion: reduce)";
const media = () => (typeof window.matchMedia === "function" ? window.matchMedia(QUERY) : null);

// When the browser cannot tell, assume the user wants less motion.
export const prefersReducedMotion = () => media()?.matches ?? true;

function subscribe(onChange: () => void) {
  const query = media();
  query?.addEventListener("change", onChange);
  return () => query?.removeEventListener("change", onChange);
}

export const useReducedMotion = () => useSyncExternalStore(subscribe, prefersReducedMotion, () => true);
