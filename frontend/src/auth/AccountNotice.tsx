// The app-level notice for the account check (docs/spec.md → Frontend structure → Signed-in state →
// Expected user). It sits above the layouts, outside the subtree that ending a session resets.

import { useSyncExternalStore } from "react";
import {
  dismissAccountNotice,
  getAccountCheck,
  retryAccountCheck,
  subscribeAccountCheck,
} from "./accountCheck";
import { cachedMe, currentGeneration, subscribeGeneration } from "./session";

export function AccountNotice() {
  const check = useSyncExternalStore(subscribeAccountCheck, getAccountCheck);
  // Re-render when a session ends or starts. Read the cached user without a query observer: this
  // component outlives every session (it sits outside the boundary), and an observer here would
  // re-attach to the new ["me"] query and fetch /api/me just as a check starts, racing it.
  useSyncExternalStore(subscribeGeneration, currentGeneration);
  const notice = check.notice;
  // Signed out (an expiry, a sign-out): the sign-in page explains itself.
  if (notice === null || cachedMe() === null) return null;

  if (notice.kind === "checking" || notice.kind === "failed") {
    const checking = notice.kind === "checking";
    return (
      <div className="account-notice" role="alert" data-testid="account-notice" data-kind={notice.kind}>
        <p>
          {checking
            ? "You're signed in to a different account in another tab. Checking which account…"
            : "Can't confirm which account is signed in."}
        </p>
        {/* No Retry during the first check; disabled while a retry runs. */}
        {(!checking || notice.retry) && (
          <button type="button" className="btn" onClick={retryAccountCheck} disabled={checking}>
            Retry
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="account-notice" role="status" data-testid="account-notice" data-kind={notice.kind}>
      <p>
        {notice.kind === "changed"
          ? `Another tab signed in as ${notice.username}. This tab now shows that account.`
          : "Your last action didn't go through because the account changed in another tab. Check and try again."}
      </p>
      <button type="button" className="btn" onClick={dismissAccountNotice}>
        Dismiss
      </button>
    </div>
  );
}
