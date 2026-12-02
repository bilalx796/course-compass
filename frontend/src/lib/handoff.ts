// Router-state hand-offs between screens (docs/spec.md → Frontend structure → Step 3b →
// Hand-offs; Step 4 → Open in planner). Never saved, never in the URL. The receiving screen treats
// the state as optional: missing or the wrong shape (a typed URL, a new tab; the browser may also
// keep it across a reload) means the empty screen.

/** Audit's *Ask the advisor*: the question is put in the advisor's box, not sent. */
export interface AdvisorHandoff {
  question: string;
}

/** One course of an advisor draft, as the planner's PlanIn entries take it. */
export interface PlanEntryHandoff {
  course_id: string;
  term: string;
  credits: number;
}

/**
 * Audit's *Open planner* and Explore's *Add to what-if* send `{programs}`; the advisor's *Open in
 * planner* adds `entries` and `from_advisor_run_id`. Nothing is saved by handing it over.
 */
export interface PlannerHandoff {
  programs: string[];
  entries?: PlanEntryHandoff[];
  from_advisor_run_id?: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isEntry(value: unknown): value is PlanEntryHandoff {
  return (
    isRecord(value) &&
    typeof value.course_id === "string" &&
    typeof value.term === "string" &&
    typeof value.credits === "number"
  );
}

export function readAdvisorHandoff(state: unknown): AdvisorHandoff | null {
  if (!isRecord(state) || typeof state.question !== "string") return null;
  return { question: state.question };
}

export function readPlannerHandoff(state: unknown): PlannerHandoff | null {
  if (!isRecord(state) || !Array.isArray(state.programs)) return null;
  if (!state.programs.every((slug) => typeof slug === "string")) return null;
  const out: PlannerHandoff = { programs: [...state.programs] };
  if (state.entries !== undefined) {
    if (!Array.isArray(state.entries) || !state.entries.every(isEntry)) return null;
    out.entries = state.entries.map(({ course_id, term, credits }) => ({ course_id, term, credits }));
  }
  if (state.from_advisor_run_id !== undefined) {
    if (typeof state.from_advisor_run_id !== "number") return null;
    out.from_advisor_run_id = state.from_advisor_run_id;
  }
  return out;
}

export function advisorQuestion(label: string, programName: string): string {
  return `What could I take to finish '${label}' for ${programName}?`;
}
