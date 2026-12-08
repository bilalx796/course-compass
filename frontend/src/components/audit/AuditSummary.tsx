// The audit's headline lines, as sent (docs/spec.md → Frontend structure → Step 3b → Ineligible,
// Summary; Restyle → Degree Audit summary: the large X of Y and the bar). Shared by Degree Audit
// and the advisor's summary card (Step 4).

import type { ProgramAudit } from "../../api/types";
import { FLAG_LINES, shownFlags } from "./flags";

export function IneligibleNotice({ audit }: { audit: ProgramAudit }) {
  if (audit.eligible) return null;
  return (
    <p className="notice warn" role="status" data-testid="ineligible">
      Not available with your declared program: {audit.ineligible_because.join(", ")}.
    </p>
  );
}

export function SummaryLines({ audit }: { audit: ProgramAudit }) {
  const { x, y } = audit.x_of_y;
  const remaining = audit.courses_remaining;
  return (
    <>
      <p className="summary-line" data-testid="x-of-y">
        <span className="summary-count">
          {x} of {y}
        </span>{" "}
        <span className="summary-words">requirements satisfied or in progress</span>
      </p>
      <p className="muted" data-testid="courses-remaining">
        About {remaining} more {remaining === 1 ? "course" : "courses"} to take
      </p>
      {/* The text says the same, so the bar is hidden from screen readers (Restyle → Degree Audit summary). */}
      {y > 0 && (
        <div className="progress" aria-hidden="true" data-testid="progress">
          <span style={{ width: `${Math.min(100, (x / y) * 100)}%` }} />
        </div>
      )}
      {shownFlags(audit.flags).length > 0 && (
        <ul className="flag-lines">
          {shownFlags(audit.flags).map((flag) => (
            <li key={flag} data-flag={flag}>
              {FLAG_LINES[flag]}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
