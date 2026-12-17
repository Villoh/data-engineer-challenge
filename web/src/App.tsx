import { useState } from "react";
import { ApiError, type Country } from "./api/client";
import { useFreshness } from "./api/hooks";
import { CountryPanel } from "./components/CountryPanel";
import { Filters } from "./components/Filters";
import { NoDataYet } from "./components/NoDataYet";
import { FreshnessBadge } from "./components/FreshnessBadge";
import { StorePanel } from "./components/StorePanel";
import { LogoMark } from "./components/icons";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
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
      <CountryPanel country={country} range={range} lastBusinessDate={lastBusinessDate} />
      <StorePanel key={country} country={country} range={range} />
      <TopProductsPanel country={country} range={range} />
    </div>
  );
}

export default function App() {
  const freshness = useFreshness();
  const noDataYet = freshness.error instanceof ApiError && freshness.error.status === 503;
  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 pt-6 pb-16 sm:px-6 sm:pt-10 lg:px-8">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-4">
        <div className="flex min-w-0 items-center gap-4">
          <LogoMark />
          <div className="min-w-0">
            <h1 className="font-display text-display tracking-tight">Retail KPIs</h1>
            <p className="mt-1 text-sm text-muted">Net sales, returns and best sellers by country and store</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 sm:ms-auto">
          {!noDataYet && <FreshnessBadge />}
          <ThemeSwitcher />
        </div>
      </header>
      <main>
        {freshness.data && <Dashboard lastBusinessDate={freshness.data.last_business_date} />}
        {noDataYet && <NoDataYet onCheckAgain={() => freshness.refetch()} />}
      </main>
    </div>
  );
}
