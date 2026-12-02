// What a failed import's *Retry* and *Write rules by hand* reuse (docs/spec.md → Step 7a →
// /admin/imports/:id). Never empty or made-up text: if the pasted text isn't available, the page
// says so instead.

import type { ImportRow, ProgramForm } from "../../api/types";

/** Router state the program form leaves when it starts an import. */
export interface ImportHandoff {
  program_form: ProgramForm;
  source_text: string;
}

export function readImportHandoff(state: unknown): ImportHandoff | null {
  if (typeof state !== "object" || state === null) return null;
  const { program_form, source_text } = state as Record<string, unknown>;
  if (typeof source_text !== "string" || source_text === "") return null;
  if (typeof program_form !== "object" || program_form === null) return null;
  return { program_form: program_form as ProgramForm, source_text };
}

/** The pasted text: from the import row when the API sends it, else from the router state. */
export function pastedText(row: ImportRow, handoff: ImportHandoff | null): string | null {
  const fromRow = (row as ImportRow & { source_text?: unknown }).source_text;
  if (typeof fromRow === "string" && fromRow !== "") return fromRow;
  return handoff?.source_text ?? null;
}

export const TEXT_UNAVAILABLE = "The pasted text isn't available here. Start again from Admin programs.";
