// Audit queries (docs/spec.md → Frontend structure → Step 3b → Data). Record writes and
// declared-program saves invalidate the ["audit"] prefix (components/record/queries.ts).

import { useQuery } from "@tanstack/react-query";
import { getProgramNames } from "../../api/auth";
import { getAudit, getPrograms } from "../../api/programs";
import { useMe } from "../../auth/useMe";
import { PROGRAM_NAMES_KEY } from "../record/queries";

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

/**
 * The program bare /audit opens: the first declared program, in saved order, with a published slug;
 * `null` when none has one. `undefined` while loading, or when the program names failed (`names`
 * has the error): a failed list is never an empty result.
 */
export function useDeclaredSlug() {
  const me = useMe();
  const names = useQuery({
    queryKey: PROGRAM_NAMES_KEY,
    queryFn: getProgramNames,
    staleTime: Infinity, // as on My record
  });
  if (!me.data || !names.data) return { slug: undefined, me, names };
  const slugByName = new Map(names.data.map((entry) => [entry.name, entry.slug]));
  const slug =
    me.data.declared_programs
      .map((name) => slugByName.get(name) ?? null)
      .find((candidate): candidate is string => candidate !== null) ?? null;
  return { slug, me, names };
}
