import { useId, type ReactNode } from "react";
import { useThemePreference, type ThemePreference } from "../theme";
import { MonitorIcon, MoonIcon, SunIcon } from "./icons";

const OPTIONS: { value: ThemePreference; label: string; icon: ReactNode }[] = [
  { value: "system", label: "System", icon: <MonitorIcon /> },
  { value: "light", label: "Light", icon: <SunIcon /> },
  { value: "dark", label: "Dark", icon: <MoonIcon /> },
];

// Native radios: arrow keys, one tab stop and the checked state come for free.
export function ThemeSwitcher() {
  const [preference, choose] = useThemePreference();
  const name = useId();
  return (
    <fieldset className="flex rounded-full border border-line bg-sunken p-0.5">
      <legend className="sr-only">Theme</legend>
      {OPTIONS.map(({ value, label, icon }) => (
        <label
          key={value}
          title={label}
          className="relative grid size-10 cursor-pointer place-items-center rounded-full text-muted transition-colors duration-(--duration-fast) hover:text-fg has-checked:bg-surface has-checked:text-fg has-checked:shadow-card has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-focus"
        >
          <input
            type="radio"
            name={name}
            value={value}
            checked={preference === value}
            onChange={() => choose(value)}
            // Named on the input itself: a hidden text in the label was read twice ("System radio, System").
            aria-label={label}
            className="sr-only"
          />
          {icon}
        </label>
      ))}
    </fieldset>
  );
}
