// The account check after a 409 `user_mismatch`
// (docs/spec.md → Frontend structure → Signed-in state → Expected user).
//
// Another tab signed in as someone else, so this tab's requests went to that account. At once the
// protected pages stop rendering; one /api/me request (no automatic retry) then says who is signed
// in. Every attempt, *Retry* included, is judged against the checked user: the one on screen when
// the first mismatch started the check. Each attempt is tied to the session generation it started
// in and to its own attempt number, so a late answer can't restore an old session after a sign-in,
// a sign-out or an account change.

import { getMe } from "../api/auth";
import { isApiError, isStale, isUserMismatch } from "../api/errors";
import type { Me } from "../api/types";
import {
  cachedMe,
  currentGeneration,
  expireSession,
  ME_KEY,
  queryClient,
  setSessionExpiredHandler,
  setUserMismatchHandler,
  switchAccount,
} from "./session";

export type AccountNoticeKind =
  | { kind: "checking"; retry: boolean }
  | { kind: "failed" }
  | { kind: "changed"; username: string }
  | { kind: "same" };

export interface AccountCheckState {
  /** "idle": pages shown. "checking" and "failed": the protected pages are hidden. */
  phase: "idle" | "checking" | "failed";
  notice: AccountNoticeKind | null;
}

const IDLE: AccountCheckState = { phase: "idle", notice: null };
let state: AccountCheckState = IDLE;
const listeners = new Set<() => void>();
/** Bumped by every attempt and by clearAccountCheck(): an older attempt's answer is ignored. */
let attempt = 0;
/**
 * The user on screen when the first `user_mismatch` started the check. Kept across *Retry*: while
 * the check has failed, background revalidation may cache another user, and judging a retry against
 * that one would turn an account change into the "same user" outcome. Null whenever idle.
 */
let checkedUser: Me | null = null;

export function getAccountCheck(): AccountCheckState {
  return state;
}

export function subscribeAccountCheck(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function set(next: AccountCheckState): void {
  state = next;
  if (next.phase === "idle") checkedUser = null;
  listeners.forEach((listener) => listener());
}

/** While true, RequireRole renders nothing of the protected pages. */
export function pagesHidden(): boolean {
  return state.phase !== "idle";
}

/**
 * A sign-in, sign-up or explicit sign-out, or an expiry (after the session has ended): whatever the
 * check was doing no longer matters.
 */
export function clearAccountCheck(): void {
  attempt += 1;
  checkedUser = null;
  if (state !== IDLE) set(IDLE);
}

/** *Dismiss* on the notice, once the pages are back. */
export function dismissAccountNotice(): void {
  if (state.phase === "idle" && state.notice !== null) set(IDLE);
}

/** The global error handler's hook. Another mismatch while a check runs, or after it failed, joins it. */
function startAccountCheck(): void {
  if (state.phase !== "idle") return;
  const shown = cachedMe();
  if (shown === null) return; // nothing private on screen
  checkedUser = shown;
  void run(shown);
}

/** *Retry* after a failed check: one more single request. */
export function retryAccountCheck(): void {
  if (state.phase !== "failed" || checkedUser === null) return;
  void run(checkedUser);
}

/** One attempt, judged against `shown` (the checked user). */
async function run(shown: Me): Promise<void> {
  const mine = ++attempt;
  const generation = currentGeneration();
  set({ phase: "checking", notice: { kind: "checking", retry: state.phase === "failed" } });

  // Cancel a background /api/me fetch in flight: this check's single request decides.
  await queryClient.cancelQueries({ queryKey: ME_KEY });
  let me: Me;
  try {
    me = await getMe(); // through api.ts, not the query: no retry, and late answers are stale
  } catch (error) {
    if (mine !== attempt) return; // cleared by a sign-in or sign-out, or superseded
    if (isStale(error) || currentGeneration() !== generation) return sessionMoved(shown);
    if (isApiError(error) && error.status === 401) {
      expireSession(); // ends the session (the guard sends to /signin), then clears the check
      return;
    }
    set({ phase: "failed", notice: { kind: "failed" } }); // can't tell: stay hidden
    return;
  }
  if (mine !== attempt) return;
  if (currentGeneration() !== generation) return sessionMoved(shown);

  // Background revalidation may have cached another user while the check had failed: the session
  // on screen follows the answer, the notice compares it with the checked user.
  const cached = cachedMe();
  if (cached === null || cached.id !== me.id) switchAccount(me); // nothing of the old account survives
  else queryClient.setQueryData(ME_KEY, me);
  if (me.id !== shown.id) {
    set({ phase: "idle", notice: { kind: "changed", username: me.username } });
    return;
  }
  // The same account (another tab switched away and back). The refused requests' errors are
  // dropped, so the pages remount fresh and fetch again.
  queryClient.removeQueries({ predicate: (query) => isUserMismatch(query.state.error) });
  set({ phase: "idle", notice: { kind: "same" } });
}

/**
 * The session changed while an attempt ran, not through this check (sign-in and sign-out clear the
 * check first, so their attempts never get here):
 * - an expiry: nothing private is left, so the check ends;
 * - an account change seen by a background /api/me answer (for example the page's own
 *   revalidation on mount, cancelled by this check but already on its way): that fresh answer
 *   names the account, so the attempt ends as "changed", as if it had seen it itself;
 * - anything else: the check counts as failed (pages hidden, *Retry*).
 * After a check has failed, no attempt runs, so background revalidation never unhides the pages.
 */
function sessionMoved(shown: Me): void {
  const now = cachedMe();
  if (now === null) set(IDLE);
  else if (now.id !== shown.id) set({ phase: "idle", notice: { kind: "changed", username: now.username } });
  else set({ phase: "failed", notice: { kind: "failed" } });
}

setUserMismatchHandler(startAccountCheck);
setSessionExpiredHandler(clearAccountCheck);
