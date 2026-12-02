// My record's query keys and cache rules (docs/spec.md → Frontend structure → Step 2).

import { BAD_RESPONSE_MESSAGE, isApiError } from "../../api/errors";
import { queryClient } from "../../auth/session";

export const RECORD_KEY = ["record"] as const;
export const PROGRAM_NAMES_KEY = ["program-names"] as const;

export function pickerKey(q: string) {
  return ["courses", "picker", q] as const;
}

export function courseKey(courseId: string) {
  return ["course", courseId] as const;
}

/**
 * No optimistic updates: after a record write succeeds, refetch everything the record feeds, so
 * every number on screen is the server's. `["audit"]` and `["discovery"]` are used from step 3.
 */
export function invalidateAfterRecordWrite(): void {
  void queryClient.invalidateQueries({ queryKey: RECORD_KEY });
  invalidateProgramViews();
}

/** After a record write or a change of declared programs. */
export function invalidateProgramViews(): void {
  void queryClient.invalidateQueries({ queryKey: ["audit"] });
  void queryClient.invalidateQueries({ queryKey: ["discovery"] });
  void queryClient.invalidateQueries({ queryKey: ["plans", "project"] }); // the planner's projection
}

export function messageOf(error: unknown): string {
  return isApiError(error) && error.message ? error.message : BAD_RESPONSE_MESSAGE;
}

/** "3", "1.5": credits are JSON numbers with at most one decimal place. */
export function formatCredits(credits: number): string {
  return String(credits);
}
