// The four engine statuses (docs/spec.md → Frontend structure → Step 3b → Status badges; Program
// rules → Statuses). A status is shown exactly as the API sent it, never changed here.

import type { AuditStatus } from "../../api/types";

const LABELS: Record<AuditStatus, string> = {
  satisfied: "✓ Satisfied",
  in_progress: "◔ In Progress",
  needs_review: "? Needs Review",
  not_yet: "○ Not Yet",
};

const ORDER: AuditStatus[] = ["satisfied", "in_progress", "not_yet", "needs_review"];

export function StatusBadge({ status }: { status: AuditStatus }) {
  return (
    <span className={`badge badge-${status}`} data-status={status}>
      {LABELS[status]}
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
