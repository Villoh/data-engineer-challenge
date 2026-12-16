import { useState } from "react";
import { ApiError, type Country } from "./api/client";
import { useFreshness } from "./api/hooks";
import { CountryPanel } from "./components/CountryPanel";
import { Filters } from "./components/Filters";
import { NoDataYet } from "./components/NoDataYet";
import { FreshnessBadge } from "./components/FreshnessBadge";
import { StorePanel } from "./components/StorePanel";
import { TopProductsPanel } from "./components/TopProductsPanel";
import { defaultRange, validateRange } from "./lib/dates";

function Dashboard({ lastBusinessDate }: { lastBusinessDate: string }) {
  const [country, setCountry] = useState<Country>("ES");
  // The inputs follow what the user types; panels only get a range that passed validation.
  const [draft, setDraft] = useState(() => defaultRange(lastBusinessDate));
  const [range, setRange] = useState(draft);
  const rangeError = validateRange(draft);

  return (
    <div className="space-y-6">
      <Filters
        country={country}
        onCountry={setCountry}
        range={draft}
        onRange={(next) => {
          setDraft(next);
          if (!validateRange(next)) setRange(next);
        }}
        rangeError={rangeError}
      />
      <CountryPanel country={country} range={range} />
      <StorePanel key={country} country={country} range={range} />
      <TopProductsPanel country={country} range={range} />
    </div>
  );
}

export default function App() {
  const freshness = useFreshness();
  const noDataYet = freshness.error instanceof ApiError && freshness.error.status === 503;
  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Retail KPIs</h1>
          <p className="text-sm text-muted">Net sales, returns and best sellers by country and store</p>
        </div>
        {!noDataYet && <FreshnessBadge />}
      </header>
      <main>
        {freshness.data && <Dashboard lastBusinessDate={freshness.data.last_business_date} />}
        {noDataYet && <NoDataYet onCheckAgain={() => freshness.refetch()} />}
      </main>
    </div>
  );
}
