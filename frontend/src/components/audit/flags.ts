// The line shown for each audit flag (docs/spec.md → Frontend structure → Step 3b → Summary), on
// the audit page and the Explore cards (Step 6).

import type { AuditFlag } from "../../api/types";

// `needs_review` has no line: each row already shows its own *Needs Review* badge.
export const FLAG_LINES: Record<AuditFlag, string | null> = {
  needs_review: null,
  degree_requirements_not_checked:
    "University and L&S degree requirements are not checked by Course Compass; see DARS.",
  // Program rules → Double counting and sharing.
  sharing_disclaimer:
    "Assumes courses can also count toward your major; this certificate's Guide page sets no limit. Confirm with an advisor.",
};

/** The flags that have a line, in the API's order. */
export function shownFlags(flags: AuditFlag[]): AuditFlag[] {
  return flags.filter((flag) => FLAG_LINES[flag] !== null);
}
