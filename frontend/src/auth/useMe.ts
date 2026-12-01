// The signed-in user (docs/spec.md → Frontend structure → Signed-in state).

import { useQuery } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { getMe } from "../api/auth";
import { isApiError, isStale } from "../api/errors";
import type { Me } from "../api/types";
import {
  cachedMe,
  expireSession,
  getSignOutState,
  mayFetchMe,
  ME_KEY,
  subscribeSignOut,
  switchAccount,
} from "./session";
import { isSigningIn, subscribeSigningIn } from "./signOut";

/** Compares each /api/me answer with the cached user to spot an expiry or an account change. */
async function fetchMe(): Promise<Me | null> {
  // Signing out: the server may still hold the old session, so don't ask (Sign-out). The query is
  // disabled then too; this covers a fetch started some other way.
  if (!mayFetchMe()) return null;
  const previous = cachedMe(); // nothing cached yet counts as null
  let me: Me;
  try {
    me = await getMe();
  } catch (error) {
    if (isStale(error)) throw error; // an old session's answer: changes nothing
    if (isApiError(error) && error.status === 401) {
      if (previous !== null) expireSession(); // the session expired
      return null;
    }
    throw error; // network, 5xx, bad_response: a cached user is kept (TanStack keeps data)
  }
  if (previous !== null && previous.id !== me.id) {
    switchAccount(me); // another account signed in, for example in another tab
  }
  return me;
}

/** Re-renders on sign-out progress: pending, failed, done. */
export function useSignOutState() {
  return useSyncExternalStore(subscribeSignOut, getSignOutState);
}

/** Whether a sign-in or sign-up request is in flight (the sign-in / sign-out lock). */
export function useSigningIn() {
  return useSyncExternalStore(subscribeSigningIn, isSigningIn);
}

export function useMe() {
  const signingOut = useSignOutState().status !== "idle";
  return useQuery({
    queryKey: ME_KEY,
    queryFn: fetchMe,
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    enabled: !signingOut,
  });
}
