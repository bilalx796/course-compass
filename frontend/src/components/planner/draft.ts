// The plan being edited, as plain data (docs/spec.md → Frontend structure → Step 5). Only *Save*
// writes it; everything here is local until then.

import type { PlanEntryIn, PlanIn, PlanOut, ProjectIn } from "../../api/types";
import type { PlannerHandoff } from "../../lib/handoff";

export const MAX_EXTRA_PROGRAMS = 3;
export const MAX_TERMS = 10;
export const MAX_COURSES_PER_TERM = 10;

export interface DraftEntry {
  course_id: string;
  term: string;
  credits: number;
  /** Known from a saved plan or a search result; an advisor draft carries neither. */
  code?: string;
  title?: string;
  /** A saved entry whose term has started. */
  started?: boolean;
}

export interface PlanDraft {
  name: string;
  /** Extra programs, besides the declared published ones (always projected). */
  programs: string[];
  entries: DraftEntry[];
  /** Columns, including empty ones; always includes every entry's term. */
  terms: string[];
  fromAdvisorRunId: number | null;
}

export function sortedTerms(terms: Iterable<string>): string[] {
  return [...new Set(terms)].sort();
}

/** "New plan", or "New plan 2", "New plan 3", … when the name is taken. */
export function defaultName(base: string, taken: readonly string[]): string {
  if (!taken.includes(base)) return base;
  for (let n = 2; ; n++) {
    const name = `${base} ${n}`;
    if (!taken.includes(name)) return name;
  }
}

export function emptyDraft(name: string): PlanDraft {
  return { name, programs: [], entries: [], terms: [], fromAdvisorRunId: null };
}

export function draftFromPlan(plan: PlanOut): PlanDraft {
  const entries = plan.entries.map((e) => ({
    course_id: e.course_id, term: e.term, credits: e.credits, code: e.code, title: e.title, started: e.started,
  }));
  return {
    name: plan.name,
    programs: [...plan.programs],
    entries,
    terms: sortedTerms(entries.map((e) => e.term)),
    fromAdvisorRunId: plan.from_advisor_run_id,
  };
}

export interface HandoffStart {
  draft: PlanDraft;
  /** The 3 extras kept when more remained after dropping declared ones (for the notice), else null. */
  kept: string[] | null;
}

/** A new plan, from the Audit / Explore `{programs}` or the advisor's draft hand-off. */
export function draftFromHandoff(
  handoff: PlannerHandoff | null,
  declared: ReadonlySet<string>,
  taken: readonly string[],
): HandoffStart {
  const fromAdvisor = handoff?.from_advisor_run_id ?? null;
  const draft = emptyDraft(defaultName(fromAdvisor !== null ? "Advisor draft" : "New plan", taken));
  if (!handoff) return { draft, kept: null };
  const extras = [...new Set(handoff.programs)].filter((slug) => !declared.has(slug));
  const programs = extras.slice(0, MAX_EXTRA_PROGRAMS);
  const entries = (handoff.entries ?? []).map(({ course_id, term, credits }) => ({ course_id, term, credits }));
  return {
    draft: { ...draft, programs, entries, terms: sortedTerms(entries.map((e) => e.term)), fromAdvisorRunId: fromAdvisor },
    kept: extras.length > MAX_EXTRA_PROGRAMS ? programs : null,
  };
}

function entryKey(e: { course_id: string; term: string; credits: number }): string {
  return `${e.term}|${e.course_id}|${e.credits}`;
}

/** Whether two drafts would save the same plan (empty columns don't count). */
export function sameContent(a: PlanDraft, b: PlanDraft): boolean {
  return (
    a.name.trim() === b.name.trim() &&
    JSON.stringify([...a.programs].sort()) === JSON.stringify([...b.programs].sort()) &&
    JSON.stringify(a.entries.map(entryKey).sort()) === JSON.stringify(b.entries.map(entryKey).sort())
  );
}

function entriesIn(draft: PlanDraft): PlanEntryIn[] {
  return [...draft.entries]
    .sort((x, y) => (x.term === y.term ? 0 : x.term < y.term ? -1 : 1))
    .map(({ course_id, term, credits }) => ({ course_id, term, credits }));
}

/** The projection's body; null when there is nothing to project. */
export function projectBody(draft: PlanDraft): ProjectIn | null {
  if (draft.entries.length === 0 && draft.programs.length === 0) return null;
  return { programs: [...draft.programs], entries: entriesIn(draft) };
}

export function planIn(draft: PlanDraft, create: boolean): PlanIn {
  const body: PlanIn = { name: draft.name.trim(), programs: [...draft.programs], entries: entriesIn(draft) };
  if (create && draft.fromAdvisorRunId !== null) body.from_advisor_run_id = draft.fromAdvisorRunId;
  return body;
}
