import { useState } from "react";
import { ApiError, type Country } from "./api/client";
import { useFreshness, useReloadOnNewLoad } from "./api/hooks";
import { AnnouncerProvider } from "./components/Announcer";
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
        lastBusinessDate={lastBusinessDate}
      />
      {/* Wrappers mount once, so the reveal plays on page load and not when a panel remounts. */}
      <div className="reveal [--reveal-index:2]">
        <CountryPanel country={country} range={range} lastBusinessDate={lastBusinessDate} />
      </div>
      <div className="reveal [--reveal-index:3]">
        <StorePanel key={country} country={country} range={range} />
      </div>
      <div className="reveal [--reveal-index:4]">
        <TopProductsPanel country={country} range={range} />
      </div>
    </div>
  );
}

export default function App() {
  const freshness = useFreshness();
  const noDataYet = freshness.error instanceof ApiError && freshness.error.status === 503;
  useReloadOnNewLoad(freshness.data?.loaded_at);
  return (
    <AnnouncerProvider>
      <a
        href="#main"
        // Focus the target explicitly: following a fragment does not move keyboard focus everywhere.
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main")?.focus();
        }}
        className="sr-only z-50 rounded-md bg-accent text-sm font-semibold text-on-accent shadow-raised focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-3"
      >
        Skip to content
      </a>
      <div className="mx-auto max-w-7xl space-y-6 px-3 pt-6 pb-16 min-[24rem]:px-4 sm:px-6 sm:pt-10 lg:px-8 min-[110rem]:max-w-[100rem]">
        <header className="reveal flex flex-wrap items-center gap-x-6 gap-y-4">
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
        <main id="main" tabIndex={-1} className="scroll-mt-4 outline-none">
          {freshness.data && <Dashboard lastBusinessDate={freshness.data.last_business_date} />}
          {noDataYet && <NoDataYet onCheckAgain={() => freshness.refetch()} />}
        </main>
      </div>
    </AnnouncerProvider>
  );
}
