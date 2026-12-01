// Explicit sign-out (docs/spec.md → Frontend structure → Signed-in state → Sign-out).
//
// The old user disappears first and the server is asked second, so a slow or failed request never
// leaves private data on screen. Until the server confirms, the tab stays "signing out" and
// ["me"] isn't fetched: a server session that is still alive can't sign the old user back in.

import { signOut as postSignOut } from "../api/auth";
import { BAD_RESPONSE_MESSAGE, isApiError } from "../api/errors";
import type { Me } from "../api/types";
import { clearAccountCheck } from "./accountCheck";
import { endSession, getSignOutState, replaceWith, setSignOutState, startSession } from "./session";

// ---- the lock: sign-in and sign-out are never in flight together -------------------------------
// A sign-out response arriving after a new sign-in would clear the new user's cookie. Sign-out's
// side of the lock is its `pending` status; sign-in's is this flag. Kept here, not in the page,
// so a remount or a double click can't lose it.

let signingIn = false;
const signInListeners = new Set<() => void>();

export function isSigningIn(): boolean {
  return signingIn;
}

export function subscribeSigningIn(listener: () => void): () => void {
  signInListeners.add(listener);
  return () => signInListeners.delete(listener);
}

function setSigningIn(next: boolean): void {
  signingIn = next;
  signInListeners.forEach((listener) => listener());
}

/**
 * Sign-in or sign-up: sends the request (outside the session, so an old session's 401 or
 * cancellation can't cancel it) and starts the session on success. Errors are thrown for the form.
 * Refused, doing nothing, while a sign-in or a sign-out request is in flight.
 */
export async function signInWith(send: () => Promise<Me>): Promise<void> {
  if (signingIn || getSignOutState().status === "pending") return;
  setSigningIn(true);
  try {
    const me = await send();
    clearAccountCheck();
    startSession(me);
  } finally {
    setSigningIn(false);
  }
}

/** The *Sign out* button. In the spec's order: flag, end the session, go to /signin, send. */
export function signOut(): void {
  clearAccountCheck();
  setSignOutState({ status: "pending", message: "" });
  endSession({ signOut: true });
  replaceWith("/signin");
  void send();
}

/** *Retry sign-out* on /signin, after a failure. */
export function retrySignOut(): void {
  if (getSignOutState().status !== "failed" || signingIn) return;
  setSignOutState({ status: "pending", message: "" });
  void send();
}

async function send(): Promise<void> {
  try {
    await postSignOut();
  } catch (error) {
    // A 401: the session had already expired, so it is gone on the server too.
    if (!(isApiError(error) && error.status === 401)) {
      const message = isApiError(error) && error.message ? error.message : BAD_RESPONSE_MESSAGE;
      setSignOutState({ status: "failed", message });
      return;
    }
  }
  setSignOutState({ status: "idle", message: "" }); // ["me"] is fetched again: null
}
