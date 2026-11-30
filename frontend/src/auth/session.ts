// Session generation and isolation (docs/spec.md → Frontend structure → Session isolation).
//
// One user's private data must never show for the next user in the same tab. Every in-session
// request records the generation it started in; ending a session bumps the generation, aborts the
// old requests, clears the cache and remounts the app's route tree, so late answers are dropped.

import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { isApiError, isStale } from "../api/errors";
import type { Me, Role } from "../api/types";

let generation = 0;
let controller = new AbortController();
const listeners = new Set<() => void>();

export function currentGeneration(): number {
  return generation;
}

export function currentSignal(): AbortSignal {
  return controller.signal;
}

/** For useSyncExternalStore: the route tree is keyed by the generation. */
export function subscribeGeneration(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

// ---- navigation, set by main.tsx once the router exists ----------------------------------------

interface Navigator {
  navigate: (to: string, options?: { replace?: boolean }) => void;
  pathname: () => string;
}

let navigator: Navigator | null = null;

export function setNavigator(next: Navigator): void {
  navigator = next;
}
// ---- roles and home pages ----------------------------------------------------------------------

const STUDENT_PREFIXES = ["/record", "/audit", "/discover", "/advisor", "/planner"];

export function homeFor(role: Role): string {
  return role === "admin" ? "/admin" : "/record";
}

/** Whether a role may see a path; used to pick where to go after sign-in or an account change. */
export function canSee(role: Role, pathname: string): boolean {
  const under = (prefix: string) => pathname === prefix || pathname.startsWith(prefix + "/");
  if (role === "admin") return under("/admin");
  return STUDENT_PREFIXES.some(under);
}

// ---- the query client --------------------------------------------------------------------------

function shouldRetry(failureCount: number, error: unknown): boolean {
  if (isStale(error)) return false;
  if (isApiError(error) && error.status >= 400 && error.status < 500) return false;
  return failureCount < 3; // TanStack Query's default
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: (error) => handleSessionError(error) }),
  mutationCache: new MutationCache({ onError: (error) => handleSessionError(error) }),
  defaultOptions: {
    queries: { retry: shouldRetry },
    mutations: { retry: false },
  },
});

export const ME_KEY = ["me"] as const;

export function cachedMe(): Me | null {
  return queryClient.getQueryData<Me | null>(ME_KEY) ?? null;
}

// ---- ending and starting sessions --------------------------------------------------------------

/** Sign-out, an expiry or an account change. The order is fixed by the spec. */
export function endSession(): void {
  generation += 1;
  controller.abort();
  controller = new AbortController();
  void queryClient.cancelQueries();
  queryClient.clear();
  queryClient.setQueryData(ME_KEY, null);
  listeners.forEach((listener) => listener()); // resets the route tree
}

/** After a successful sign-in or sign-up. */
export function startSession(me: Me): void {
  endSession();
  queryClient.setQueryData(ME_KEY, me);
}

/** `/api/me` returned a different user: drop everything of the old one. */
export function switchAccount(me: Me): void {
  startSession(me);
  if (navigator && !canSee(me.role, navigator.pathname())) {
    navigator.navigate(homeFor(me.role), { replace: true });
  }
}

/**
 * The global error handler for queries and mutations. A 401 from a request of the current session
 * is an expiry. Sign-in and sign-up don't go through here (they run outside the session), and
 * `/api/me` turns its 401 into `null` itself.
 */
export function handleSessionError(error: unknown): void {
  if (isStale(error)) return;
  if (isApiError(error) && error.status === 401 && cachedMe() !== null) endSession();
}
