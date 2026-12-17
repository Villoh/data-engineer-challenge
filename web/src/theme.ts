import { useCallback, useState } from "react";
import { prefersReducedMotion } from "./motion";

// The inline script in index.html applies the stored theme before the first paint; it must use the
// same key and values (document.test.ts runs it against these constants).
export const THEME_STORAGE_KEY = "retail-theme";
export const FORCED_THEMES = ["light", "dark"] as const;
export type ThemePreference = "system" | (typeof FORCED_THEMES)[number];

const isForced = (value: unknown): value is (typeof FORCED_THEMES)[number] =>
  (FORCED_THEMES as readonly unknown[]).includes(value);

// Storage throws a DOMException when the browser blocks it (privacy settings): the theme then lasts one visit.
function storage<T>(action: (store: Storage) => T, fallback: T): T {
  try {
    return action(localStorage);
  } catch (error) {
    if (error instanceof DOMException) return fallback;
    throw error;
  }
}

export function readThemePreference(): ThemePreference {
  const stored = storage((s) => s.getItem(THEME_STORAGE_KEY), null);
  return isForced(stored) ? stored : "system";
}

export function applyThemePreference(preference: ThemePreference) {
  const root = document.documentElement;
  if (preference === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", preference);
  document
    .querySelector('meta[name="color-scheme"]')
    ?.setAttribute("content", preference === "system" ? "light dark" : preference);
  // The browser bar colour: one meta per scheme, chosen by media query unless a theme is forced.
  for (const meta of document.querySelectorAll('meta[name="theme-color"]')) {
    const scheme = meta.getAttribute("data-scheme");
    const media =
      preference === "system" ? `(prefers-color-scheme: ${scheme})` : scheme === preference ? "all" : "not all";
    meta.setAttribute("media", media);
  }
  storage((s) => {
    if (preference === "system") s.removeItem(THEME_STORAGE_KEY);
    else s.setItem(THEME_STORAGE_KEY, preference);
  }, undefined);
}

export function useThemePreference() {
  const [preference, setPreference] = useState(readThemePreference);
  const choose = useCallback((next: ThemePreference) => {
    // Crossfade the whole page where the browser supports view transitions, unless motion is reduced.
    if (!prefersReducedMotion() && typeof document.startViewTransition === "function") {
      document.startViewTransition(() => applyThemePreference(next));
    } else {
      applyThemePreference(next);
    }
    setPreference(next);
  }, []);
  return [preference, choose] as const;
}
