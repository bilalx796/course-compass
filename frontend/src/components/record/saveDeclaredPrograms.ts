// Saving declared programs (docs/spec.md → Frontend structure → Step 2 → Declared programs).
// Kept out of the component so the response orderings can be tested without React.

import { putDeclaredPrograms } from "../../api/auth";
import { staleError } from "../../api/errors";
import type { Me } from "../../api/types";
import { cachedMe, currentGeneration, ME_KEY, queryClient, switchAccount } from "../../auth/session";
import { invalidateProgramViews } from "./queries";

/** Recorded when *Save programs* is pressed. */
export interface SaveStart {
  generation: number;
  userId: number | null;
}

export interface SaveVariables {
  names: string[];
  start: SaveStart;
}

export type SaveOutcome = "saved" | "account-changed" | "dropped";

/** Call at submission: `save.mutate({ names, start: startOfSave() })`. */
export function startOfSave(): SaveStart {
  return { generation: currentGeneration(), userId: cachedMe()?.id ?? null };
}

function sameSession(start: SaveStart): boolean {
  return start.generation === currentGeneration() && start.userId === (cachedMe()?.id ?? null);
}

/** The mutation's options; `onOutcome` says what happened to a successful response. */
export function saveDeclaredProgramsOptions(onOutcome?: (outcome: SaveOutcome) => void) {
  return {
    mutationFn: ({ names, start }: SaveVariables): Promise<Me> => {
      // Just before sending: the session changed since the button was pressed, so send nothing.
      // A stale error is never shown, cached or retried (api.ts errors).
      if (!sameSession(start)) return Promise.reject(staleError());
      return putDeclaredPrograms(names);
    },
    onSuccess: (next: Me, { start }: SaveVariables) => {
      // First: a result from a session that has ended or changed since the request started is
      // dropped before it touches ["me"], even though the response itself arrived in time.
      if (start.generation !== currentGeneration()) {
        onOutcome?.("dropped");
        return;
      }
      // Same session, but the server applied it to someone else (another tab signed in).
      if (start.userId !== next.id) {
        switchAccount(next);
        onOutcome?.("account-changed");
        return;
      }
      queryClient.setQueryData(ME_KEY, next);
      invalidateProgramViews();
      onOutcome?.("saved");
    },
  };
}
