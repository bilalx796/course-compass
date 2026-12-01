// Session generation and isolation (docs/spec.md → Frontend structure → Session isolation).
//
// One user's private data must never show for the next user in the same tab. Every in-session
// request records the generation it started in; ending a session bumps the generation, aborts the
// old requests, clears the cache and remounts the app's route tree, so late answers are dropped.

import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { isApiError, isStale, isUserMismatch } from "../api/errors";
import type { Me } from "../api/types";
import { canSee, homeFor } from "../routes";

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

/** Replaces the current history entry, with no router state (so no remembered page). */
export function replaceWith(to: string): void {
  navigator?.navigate(to, { replace: true });
}

// ---- signing out (docs/spec.md → Frontend structure → Signed-in state → Sign-out) -------------

export type SignOutStatus = "idle" | "pending" | "failed";

export interface SignOutState {
  status: SignOutStatus;
  /** The failure's message; empty unless `failed`. */
  message: string;
}

const SIGNING_OUT_KEY = "cc-signing-out"; // sessionStorage: survives a reload, per tab
const IDLE: SignOutState = { status: "idle", message: "" };
export const SIGN_OUT_UNCONFIRMED = "Course Compass didn't confirm it.";

function readFlag(): boolean {
  try {
    return sessionStorage.getItem(SIGNING_OUT_KEY) !== null;
  } catch {
    return false;
  }
}

function writeFlag(on: boolean): void {
  try {
    if (on) sessionStorage.setItem(SIGNING_OUT_KEY, "1");
    else sessionStorage.removeItem(SIGNING_OUT_KEY);
  } catch {
    // Storage unavailable: the flag then lasts until a reload only.
  }
}

// A reload with the flag set: whether the old request finished is unknown.
let signOutState: SignOutState = readFlag()
  ? { status: "failed", message: SIGN_OUT_UNCONFIRMED }
  : IDLE;
const signOutListeners = new Set<() => void>();

export function getSignOutState(): SignOutState {
  return signOutState;
}

export function subscribeSignOut(listener: () => void): () => void {
  signOutListeners.add(listener);
  return () => signOutListeners.delete(listener);
}

export function setSignOutState(next: SignOutState): void {
  signOutState = next;
  writeFlag(next.status !== "idle");
  signOutListeners.forEach((listener) => listener());
}

/** Whether ["me"] may be fetched: not while the tab is signing out. */
export function mayFetchMe(): boolean {
  return signOutState.status === "idle";
}

/**
 * The generation an explicit sign-out ended in, until the next session starts. The guard
 * remembers no page then (Remembered page). A reload with the flag set counts as one.
 */
let signedOutIn: number | null = signOutState.status === "idle" ? null : generation;

export function shouldRememberPage(): boolean {
  return signedOutIn !== generation;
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

// Signing out across a reload: ["me"] is never fetched, so give it its value now, or every
// page would wait on it.
if (!mayFetchMe()) queryClient.setQueryData(ME_KEY, null);

export function cachedMe(): Me | null {
  return queryClient.getQueryData<Me | null>(ME_KEY) ?? null;
}

// ---- ending and starting sessions --------------------------------------------------------------

/**
 * Sign-out, an expiry or an account change. The order is fixed by the spec. `signOut` marks an
 * explicit sign-out, so the guard remembers no page until the next session.
 */
export function endSession(options: { signOut?: boolean } = {}): void {
  generation += 1;
  signedOutIn = options.signOut ? generation : null;
  controller.abort();
  controller = new AbortController();
  void queryClient.cancelQueries();
  queryClient.clear();
  queryClient.setQueryData(ME_KEY, null);
  listeners.forEach((listener) => listener()); // resets the route tree
}

/** The session expired (a 401 on the current session): end it, then let the account check clear. */
export function expireSession(): void {
  endSession();
  onSessionExpired();
}

/** After a successful sign-in or sign-up. */
export function startSession(me: Me): void {
  endSession();
  // Signing in replaces the cookie, so an unfinished sign-out no longer matters.
  if (signOutState.status !== "idle") setSignOutState(IDLE);
  queryClient.setQueryData(ME_KEY, me);
}

/** `/api/me` returned a different user: drop everything of the old one. */
export function switchAccount(me: Me): void {
  startSession(me);
  if (navigator && !canSee(me.role, navigator.pathname())) {
    navigator.navigate(homeFor(me.role), { replace: true });
  }
}

// Set by auth/accountCheck.ts (it imports this module, so it registers itself instead).
let onUserMismatch: () => void = () => {};
let onSessionExpired: () => void = () => {};

export function setUserMismatchHandler(handler: () => void): void {
  onUserMismatch = handler;
}

export function setSessionExpiredHandler(handler: () => void): void {
  onSessionExpired = handler;
}

/**
 * The global error handler for queries and mutations. A 401 from a request of the current session
 * is an expiry; a 409 `user_mismatch` starts the account check (Signed-in state → Expected user).
 * Sign-in and sign-up don't go through here (they run outside the session), and `/api/me` turns
 * its 401 into `null` itself.
 */
export function handleSessionError(error: unknown): void {
  if (isStale(error)) return;
  if (isApiError(error) && error.status === 401 && cachedMe() !== null) expireSession();
  else if (isUserMismatch(error) && cachedMe() !== null) onUserMismatch();
}
