import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

const ANNOUNCE_WINDOW_MS = 300;

const AnnounceContext = createContext<(message: string) => void>(() => {});

// One polite live region for the whole page, so screen readers hear about changes they cannot see.
export function AnnouncerProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState("");
  const pending = useRef<string[]>([]);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  // Panels usually answer together: messages within a short window are read as one sentence instead of
  // the last one replacing the others. A repeated text gets a trailing no-break space so it is read again.
  const announce = useCallback((next: string) => {
    if (!pending.current.includes(next)) pending.current.push(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const text = `${pending.current.join(". ")}.`;
      pending.current = [];
      setMessage((prev) => (prev === text ? `${text}\u00a0` : text));
    }, ANNOUNCE_WINDOW_MS);
  }, []);
  return (
    <AnnounceContext.Provider value={announce}>
      {children}
      <div role="status" aria-live="polite" aria-atomic="true" aria-label="Announcements" className="sr-only">
        {message}
      </div>
    </AnnounceContext.Provider>
  );
}

export const useAnnounce = () => useContext(AnnounceContext);

interface Watched {
  data: unknown;
  isError: boolean;
  errorUpdatedAt: number;
}

// Speaks when the panel shows different data (react-query keeps the same reference for equal data,
// so a refresh that changes nothing stays silent) or fails. Silent on the first load.
export function useAnnounceChanges(query: Watched, label: string) {
  const announce = useContext(AnnounceContext);
  const lastData = useRef(query.data);
  const lastError = useRef(query.errorUpdatedAt);

  useEffect(() => {
    if (query.data === undefined) return;
    if (lastData.current !== undefined && lastData.current !== query.data) announce(`${label} updated`);
    lastData.current = query.data;
  }, [announce, label, query.data]);

  useEffect(() => {
    if (query.isError && query.errorUpdatedAt !== lastError.current) announce(`${label} could not be loaded`);
    lastError.current = query.errorUpdatedAt;
  }, [announce, label, query.isError, query.errorUpdatedAt]);
}
