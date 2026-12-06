// Day and night (docs/spec.md → Frontend structure → Restyle → Day and night): an icon button, the
// label in aria-label. public/theme.js sets
// `data-theme` on <html> before the page draws; this toggle switches it and saves the choice in the
// browser only (not account data, so it survives sign-out).

import { useState } from "react";
import { MoonIcon, SunIcon } from "./Icons";

const KEY = "cc-theme";
type Theme = "light" | "dark";

function current(): Theme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

export function ThemeToggle({ className = "btn theme-toggle" }: { className?: string }) {
  const [theme, setTheme] = useState<Theme>(current);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      className={className}
      data-testid="theme-toggle"
      aria-label={theme === "dark" ? "Light mode" : "Dark mode"}
      onClick={() => {
        document.documentElement.dataset.theme = next;
        try {
          localStorage.setItem(KEY, next);
        } catch {
          // Storage can be blocked; the switch still applies to this page.
        }
        setTheme(next);
      }}
    >
      {theme === "dark" ? <SunIcon /> : <MoonIcon />}
    </button>
  );
}
