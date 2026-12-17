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

// Brand mark: a shopping bag whose front is a rising bar chart.
export const LogoMark = () => (
  <svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true" focusable="false">
    <rect width="40" height="40" rx="12" fill="var(--color-accent)" />
    <path d="M14 15v-2a6 6 0 0 1 12 0v2" fill="none" stroke="var(--color-on-accent)" strokeWidth="2.2" strokeLinecap="round" />
    <path d="M15 29v-5M20 29v-8M25 29v-6" stroke="var(--color-on-accent)" strokeWidth="2.6" strokeLinecap="round" />
  </svg>
);
