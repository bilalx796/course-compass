// The four engine statuses (docs/spec.md → Frontend structure → Step 3b → Status badges; Program
// rules → Statuses). The status is the one the API sent, never changed here; only its wording
// differs for a single-course row: *Done* for satisfied, and no badge at all for not yet.

import type { AuditStatus } from "../../api/types";

const LABELS: Record<AuditStatus, string> = {
  satisfied: "✓ Satisfied",
  in_progress: "◔ In Progress",
  needs_review: "? Needs Review",
  not_yet: "○ Not Yet",
};

/** A single course in the tree: *Done* (no check mark; only *Satisfied* has one) reads better than *Satisfied*. A course not taken yet gets
 * no badge, so only unfinished requirements say *Not Yet*. */
const COURSE_LABELS: Record<AuditStatus, string> = { ...LABELS, satisfied: "Done" };

const ORDER: AuditStatus[] = ["satisfied", "in_progress", "not_yet", "needs_review"];

export function StatusBadge({ status, course = false }: { status: AuditStatus; course?: boolean }) {
  if (course && status === "not_yet") return null;
  return (
    <span className={`badge badge-${status}${course ? " badge-course" : ""}`} data-status={status}>
      {(course ? COURSE_LABELS : LABELS)[status]}
    </span>
  );
}

export function StatusLegend() {
  return (
    <p className="legend" data-testid="status-legend">
      {ORDER.map((status) => (
        <StatusBadge key={status} status={status} />
      ))}
    </p>
  );
}
