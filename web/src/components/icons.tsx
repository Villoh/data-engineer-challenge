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

// Brand mark: a shopping bag whose front is a rising bar chart.
export const LogoMark = () => (
  <svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true" focusable="false">
    <rect width="40" height="40" rx="12" fill="var(--color-accent)" />
    <path d="M14 15v-2a6 6 0 0 1 12 0v2" fill="none" stroke="var(--color-on-accent)" strokeWidth="2.2" strokeLinecap="round" />
    <path d="M15 29v-5M20 29v-8M25 29v-6" stroke="var(--color-on-accent)" strokeWidth="2.6" strokeLinecap="round" />
  </svg>
);
