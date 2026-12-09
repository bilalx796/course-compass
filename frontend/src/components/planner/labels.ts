// Display labels for engine values in the planner (docs/spec.md → Frontend structure → Step 5).

import type { PrereqStatus } from "../../api/types";

export const PREREQ_LABELS: Record<PrereqStatus, string> = {
  met: "Prerequisites met",
  met_if_planned: "Met if your planned courses are completed",
  needs_review: "Prerequisites need review",
  not_met: "Prerequisites not met",
  none_listed: "No prerequisites listed",
  not_checked: "Prerequisites not checked",
};

/** not_met and needs_review get ⚠ (never blocking). */
export function prereqText(result: PrereqStatus, note: string): string {
  const warn = result === "not_met" || result === "needs_review" ? "⚠ " : "";
  return `${warn}${PREREQ_LABELS[result]}${note ? ` ${note}` : ""}`;
}

export function remainingText(n: number): string {
  return `About ${n} more ${n === 1 ? "course" : "courses"} to take`;
}

export function xOfYText(x: number, y: number): string {
  return `${x} of ${y} requirements satisfied or in progress`;
}
