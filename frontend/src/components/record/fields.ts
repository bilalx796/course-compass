// The record form's field rules, shared by *Add a course* / *Edit* and the rows of *Add several
// courses* (docs/spec.md → Frontend structure → Step 2 → Record form; Step 2b). Plain functions only.

import { currentTerm, makeTerm, type Season } from "../../lib/terms";
import { formatCredits } from "./queries";

export const OLDER = "older";
export const T_MESSAGE = "A T credit is not taken at UW–Madison: untick this box.";

export interface Range {
  min: number;
  max: number;
}

/** A credits value is a number in range with at most one decimal place (API → Conventions). */
export function creditsProblem(text: string, range: Range): string | null {
  const value = Number(text);
  const ok = /^\d+(\.\d)?$/.test(text.trim()) && value >= range.min && value <= range.max;
  return ok ? null : `Enter a number from ${formatCredits(range.min)} to ${formatCredits(range.max)}.`;
}

/** What the term control holds: a recent term's code, "" (nothing chosen) or OLDER with its fields. */
export interface TermInput {
  choice: string;
  season: Season;
  year: string;
}

export const NO_TERM: TermInput = { choice: "", season: "Fall", year: "" };

/** The term code, or the message to show under *Term*. */
export function termValue(input: TermInput): { code: string | null; problem: string | null } {
  if (input.choice === "") return { code: null, problem: "Choose a term." };
  if (input.choice !== OLDER) return { code: input.choice, problem: null };
  const code = /^\d{4}$/.test(input.year.trim()) ? makeTerm(input.season, Number(input.year)) : null;
  if (code === null) return { code: null, problem: "Enter a four-digit year." };
  if (code > currentTerm()) {
    return { code: null, problem: "That term hasn't started; future courses belong in a plan." };
  }
  return { code, problem: null };
}
