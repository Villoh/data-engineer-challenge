import type { SVGProps } from "react";

// Inline, stroke-based icons that inherit currentColor. Decorative by default: the control carries the name.
function Icon({ children, ...props }: SVGProps<SVGSVGElement>) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      {children}
    </svg>
  );
}

export const MonitorIcon = () => (
  <Icon>
    <rect x="3" y="4" width="18" height="12" rx="2" />
    <path d="M8 20h8M12 16v4" />
  </Icon>
);

export const SunIcon = () => (
  <Icon>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
  </Icon>
);

export const MoonIcon = () => (
  <Icon>
    <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />
  </Icon>
);

export const AlertIcon = () => (
  <Icon>
    <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
    <path d="M12 9v4M12 17h.01" />
  </Icon>
);

export const RetryIcon = () => (
  <Icon width="16" height="16">
    <path d="M21 12a9 9 0 1 1-2.6-6.4L21 8" />
    <path d="M21 3v5h-5" />
  </Icon>
);

export const EmptyChartIcon = () => (
  <Icon width="28" height="28" strokeWidth="1.5">
    <path d="M3 3v18h18" />
    <path d="M7 15h.01M11 15h.01M15 15h.01M19 15h.01" />
  </Icon>
);

export const StoreIcon = () => (
  <Icon width="28" height="28" strokeWidth="1.5">
    <path d="M3 9 4.5 4h15L21 9M3 9v11h18V9M3 9h18" />
    <path d="M9 20v-6h6v6" />
  </Icon>
);

export const ClockIcon = () => (
  <Icon width="28" height="28" strokeWidth="1.5">
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3 2" />
  </Icon>
);

export const CheckIcon = () => (
  <Icon width="14" height="14" strokeWidth="2.4">
    <path d="m5 12 5 5 9-10" />
  </Icon>
);

export const ChevronIcon = ({ direction = "down" }: { direction?: "down" | "left" | "right" }) => (
  <Icon width="16" height="16" strokeWidth="2">
    <path d={{ down: "m6 9 6 6 6-6", left: "m15 6-6 6 6 6", right: "m9 6 6 6-6 6" }[direction]} />
  </Icon>
);

export const DoubleChevronIcon = ({ direction }: { direction: "left" | "right" }) => (
  <Icon width="16" height="16" strokeWidth="2">
    <path d={direction === "left" ? "m11 6-6 6 6 6M19 6l-6 6 6 6" : "m13 6 6 6-6 6M5 6l6 6-6 6"} />
  </Icon>
);

export const CalendarIcon = () => (
  <Icon>
    <rect x="3" y="5" width="18" height="16" rx="2" />
    <path d="M3 10h18M8 3v4M16 3v4" />
  </Icon>
);

// Metric icons for the KPI chips and chart captions.
export const TrendIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <path d="m3 17 6-6 4 4 8-8" />
    <path d="M15 7h6v6" />
  </Icon>
);

export const ReturnIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <path d="M9 14 4 9l5-5" />
    <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
  </Icon>
);

export const BarsIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <path d="M5 20v-7M10 20V6M15 20v-9M20 20V9" />
  </Icon>
);

export const ReceiptIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <path d="M6 3h12v18l-3-2-3 2-3-2-3 2Z" />
    <path d="M9 8h6M9 12h6" />
  </Icon>
);

export const BoxIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <path d="M21 8 12 3 3 8v8l9 5 9-5Z" />
    <path d="m3 8 9 5 9-5M12 13v8" />
  </Icon>
);

export const PercentIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <path d="M19 5 5 19" />
    <circle cx="7" cy="7" r="2.5" />
    <circle cx="17" cy="17" r="2.5" />
  </Icon>
);

export const CurrencyIcon = () => (
  <Icon width="14" height="14" strokeWidth="2">
    <circle cx="12" cy="12" r="9" />
    <path d="M15 9.5a3 3 0 0 0-3-1.5c-1.7 0-3 .9-3 2.2 0 3 6 1.6 6 4.6 0 1.3-1.3 2.2-3 2.2a3 3 0 0 1-3-1.5M12 6.5v11" />
  </Icon>
);

// Brand mark: a shopping bag whose front is a rising bar chart.
export const LogoMark = () => (
  <svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true" focusable="false">
    <rect width="40" height="40" rx="12" fill="var(--color-accent)" />
    <path d="M14 15v-2a6 6 0 0 1 12 0v2" fill="none" stroke="var(--color-on-accent)" strokeWidth="2.2" strokeLinecap="round" />
    <path d="M15 29v-5M20 29v-8M25 29v-6" stroke="var(--color-on-accent)" strokeWidth="2.6" strokeLinecap="round" />
  </svg>
);
