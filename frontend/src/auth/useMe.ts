// The signed-in user (docs/spec.md → Frontend structure → Signed-in state).

import { useQuery } from "@tanstack/react-query";
import { getMe } from "../api/auth";
import { isApiError, isStale } from "../api/errors";
import type { Me } from "../api/types";
import { cachedMe, endSession, ME_KEY, switchAccount } from "./session";

/** Compares each /api/me answer with the cached user to spot an expiry or an account change. */
async function fetchMe(): Promise<Me | null> {
  const previous = cachedMe(); // nothing cached yet counts as null
  let me: Me;
  try {
    me = await getMe();
  } catch (error) {
    if (isStale(error)) throw error; // an old session's answer: changes nothing
    if (isApiError(error) && error.status === 401) {
      if (previous !== null) endSession(); // the session expired
      return null;
    }
    throw error; // network, 5xx, bad_response: a cached user is kept (TanStack keeps data)
  }
  if (previous !== null && previous.id !== me.id) {
    switchAccount(me); // another account signed in, for example in another tab
  }
  return me;
}

export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: fetchMe,
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });
}
