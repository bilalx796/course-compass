// The line shown for each audit flag (docs/spec.md → Frontend structure → Step 3b → Summary), on
// the audit page and the Explore cards (Step 6).

import type { AuditFlag } from "../../api/types";

export const FLAG_LINES: Record<AuditFlag, string> = {
  needs_review: "Some lines need review.",
  degree_requirements_not_checked:
    "University and L&S degree requirements are not checked by Course Compass; see DARS.",
  // Program rules → Double counting and sharing.
  sharing_disclaimer:
    "Assumes courses can also count toward your major; this certificate's Guide page sets no limit. Confirm with an advisor.",
};
