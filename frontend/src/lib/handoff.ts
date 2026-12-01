// Router-state hand-offs between screens (docs/spec.md → Frontend structure → Step 3b →
// Hand-offs). Never saved, never in the URL. The receiving screen treats the state as optional:
// missing or the wrong shape (lost on a reload, a typed URL) means the empty screen.

/** Audit's *Ask the advisor*: the question is put in the advisor's box, not sent. */
export interface AdvisorHandoff {
  question: string;
}

/** Audit's *Open planner* and Explore's *Add to what-if*. */
export interface PlannerHandoff {
  programs: string[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function readAdvisorHandoff(state: unknown): AdvisorHandoff | null {
  if (!isRecord(state) || typeof state.question !== "string") return null;
  return { question: state.question };
}

export function readPlannerHandoff(state: unknown): PlannerHandoff | null {
  if (!isRecord(state) || !Array.isArray(state.programs)) return null;
  if (!state.programs.every((slug) => typeof slug === "string")) return null;
  return { programs: [...state.programs] };
}

export function advisorQuestion(label: string, programName: string): string {
  return `What could I take to finish '${label}' for ${programName}?`;
}
