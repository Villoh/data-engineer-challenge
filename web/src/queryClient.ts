import { QueryClient, type DefaultOptions } from "@tanstack/react-query";

// One factory for the app and the tests, so the tests see the production defaults.
export const createQueryClient = (overrides: DefaultOptions["queries"] = {}) =>
  new QueryClient({
    defaultOptions: { queries: { retry: 1, staleTime: 60_000, refetchOnWindowFocus: false, ...overrides } },
  });
