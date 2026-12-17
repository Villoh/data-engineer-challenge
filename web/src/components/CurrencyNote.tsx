import type { Country } from "../api/client";
import { useStores } from "../api/hooks";
import { conversionNote } from "../lib/format";

// Country KPIs and top products are in EUR by contract, also for countries that sell in another
// currency; the local currency comes from the stores of that country, never from a hardcoded map.
export function CurrencyNote({ country, target }: { country: Country; target: string }) {
  const stores = useStores(country);
  const note = conversionNote(target, stores.data?.stores.map((s) => s.currency) ?? []);
  return note;
}
