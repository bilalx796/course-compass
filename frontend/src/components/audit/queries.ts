// Audit queries (docs/spec.md → Frontend structure → Step 3b → Data). Record writes and
// declared-program saves invalidate the ["audit"] prefix (components/record/queries.ts).

import { useQuery } from "@tanstack/react-query";
import { getAudit, getPrograms } from "../../api/programs";

export const PROGRAMS_KEY = ["programs"] as const;

export function auditKey(slug: string) {
  return ["audit", slug] as const;
}

/**
 * Published programs, for the switcher, the picker and the header's *Source ↗* link (each
 * program's `source_url`). Not refetched within a session.
 */
export function usePrograms() {
  return useQuery({ queryKey: PROGRAMS_KEY, queryFn: getPrograms, staleTime: Infinity });
}

/** The audit keeps the global retry policy (Signed-in state → Retries). */
export function useAudit(slug: string) {
  return useQuery({ queryKey: auditKey(slug), queryFn: () => getAudit(slug) });
}
