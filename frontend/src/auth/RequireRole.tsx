// The route guard (docs/spec.md → Frontend structure → Guard, Remembered page).

import { useSyncExternalStore, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import type { Role } from "../api/types";
import { ErrorState, Loading } from "../components/PageState";
import { getAccountCheck, subscribeAccountCheck } from "./accountCheck";
import { shouldRememberPage } from "./session";
import { useMe } from "./useMe";

export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const location = useLocation();
  const me = useMe();
  const check = useSyncExternalStore(subscribeAccountCheck, getAccountCheck);

  // Only until ["me"] first has data: a background refetch never hides the page.
  if (me.isPending) return <Loading />;
  // No user known and /api/me failed (network, 5xx): we can't tell, so show the error.
  // A cached user with a failed refetch keeps the page (TanStack Query keeps the data).
  if (me.data == null && me.isError) {
    return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  }
  // After an explicit sign-out this guard remounts before sign-out's own navigation lands, so it
  // must not remember the page itself (Remembered page).
  if (me.data == null) {
    const state = shouldRememberPage() ? { from: location } : undefined;
    return <Navigate to="/signin" replace state={state} />;
  }
  // An account check is running or failed (Signed-in state → Expected user): nothing of a possibly
  // wrong account on screen. Rendering nothing unmounts the layout and its page, local state too.
  if (check.phase !== "idle") return null;
  if (me.data.role !== role) {
    return (
      <main className="page-state">
        <p>Not available for your account.</p>
      </main>
    );
  }
  return <>{children}</>;
}
