// The audit's headline lines, as sent (docs/spec.md → Frontend structure → Step 3b → Ineligible,
// Summary). Shared by Degree audit and the advisor's summary card (Step 4).

import type { ProgramAudit } from "../../api/types";
import { FLAG_LINES } from "./flags";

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
      <p className="summary-line">
        <b data-testid="x-of-y">
          {x} of {y} requirements satisfied or in progress
        </b>
      </p>
      <p data-testid="courses-remaining">
        About {remaining} {remaining === 1 ? "course" : "courses"} remaining
      </p>
      {audit.flags.length > 0 && (
        <ul className="flag-lines">
          {audit.flags.map((flag) => (
            <li key={flag} data-flag={flag}>
              {FLAG_LINES[flag]}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
