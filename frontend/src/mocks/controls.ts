// window.__mock: console controls for the session checks, mock mode only
// (docs/spec.md → Frontend structure → Dev server and mock mode, Session isolation).

import { getMe } from "../api/auth";
import type { Me, Role } from "../api/types";
import { cachedMe, handleSessionError, ME_KEY, queryClient } from "../auth/session";
import { targetFor, type TargetLocation } from "../routes";
import { MOCK_MARKER } from "./fixtures";
import type { AdvisorVariant } from "./fixtures";
import {
  advisorNext,
  importNext,
  expireSession,
  failNext,
  hold,
  lastHeaders,
  release,
  requests,
  switchUser,
  type Failure,
} from "./transport";

export interface MockControls {
  hold: (name: string) => void;
  release: (name?: string) => void;
  expireSession: () => void;
  switchUser: (username: string) => void;
  refetchMe: () => Promise<void>;
  sendMe: () => Promise<void>;
  me: () => Me | null;
  meHistory: () => (number | null)[];
  cache: () => { key: readonly unknown[]; data: unknown }[];
  requests: () => string[];
  failNext: (name: string, failure: Failure) => void;
  lastHeaders: (name: string) => Record<string, string> | null;
  targetFor: (role: Role, location: TargetLocation) => string;
  advisorNext: (variant: AdvisorVariant) => void;
  importNext: (what: "succeed" | "fail" | "queue") => void;
}

declare global {
  interface Window {
    __mock?: MockControls;
  }
}

/** Every value ["me"] has taken, as null or the user's id; repeats of the same value are skipped. */
const meHistory: (number | null)[] = [];

function recordMe(): void {
  const data = queryClient.getQueryData<Me | null>(ME_KEY);
  if (data === undefined) return;
  const value = data === null ? null : data.id;
  if (meHistory.length === 0 || meHistory[meHistory.length - 1] !== value) meHistory.push(value);
}

export function installControls(): void {
  queryClient.getQueryCache().subscribe((event) => {
    if (event.query.queryKey[0] === ME_KEY[0]) recordMe();
  });
  window.__mock = {
    hold,
    release,
    expireSession,
    switchUser,
    // Cancels a fetch in flight (cancelRefetch defaults to true).
    refetchMe: () => queryClient.refetchQueries({ queryKey: ME_KEY }),
    // Outside the query cache, the way a mutation does: TanStack Query can't drop this result,
    // so only the generation check can.
    sendMe: () =>
      getMe().then(
        (me) => void queryClient.setQueryData(ME_KEY, me),
        (error: unknown) => handleSessionError(error),
      ),
    me: cachedMe,
    meHistory: () => [...meHistory],
    cache: () =>
      queryClient
        .getQueryCache()
        .getAll()
        .map((query) => ({ key: query.queryKey, data: query.state.data })),
    requests,
    failNext,
    lastHeaders,
    targetFor,
    advisorNext,
    importNext,
  };
  console.info(`${MOCK_MARKER}: mock mode. Session checks: window.__mock`);
}
