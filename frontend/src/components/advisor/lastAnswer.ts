// The last question and its response (docs/spec.md → Frontend structure → Step 4 → The last
// answer). Kept in the session's query cache so it survives navigation (Open in planner → Back);
// ending a session clears the cache, so another account never sees it.

import { useQuery } from "@tanstack/react-query";
import type { AdvisorAnswer } from "../../api/types";
import { currentGeneration, queryClient } from "../../auth/session";

export interface LastAnswer {
  question: string;
  answer: AdvisorAnswer;
}

export const LAST_ANSWER_KEY = ["advisor", "last"] as const;

// Never fetched and never garbage-collected; only setLastAnswer writes it.
queryClient.setQueryDefaults(LAST_ANSWER_KEY, { gcTime: Infinity, staleTime: Infinity });

/**
 * Stores a response only if the session is still the one the request started in: a late answer
 * can't appear under another account. (api.ts already turns such an answer into `stale`.)
 */
export function setLastAnswer(value: LastAnswer, startedIn: number): boolean {
  if (currentGeneration() !== startedIn) return false;
  queryClient.setQueryData<LastAnswer>(LAST_ANSWER_KEY, value);
  return true;
}

export function useLastAnswer(): LastAnswer | undefined {
  const query = useQuery<LastAnswer | null>({
    queryKey: LAST_ANSWER_KEY,
    queryFn: () => queryClient.getQueryData<LastAnswer>(LAST_ANSWER_KEY) ?? null,
    enabled: false, // read from the cache only; never sent
  });
  return query.data ?? undefined;
}
