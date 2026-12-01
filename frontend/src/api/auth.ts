// Auth and profile endpoints (docs/spec.md → API → Endpoints).

import { api } from "./api";
import type { DemoAccounts, Me, ProgramName } from "./types";

export interface Credentials {
  username: string;
  password: string;
}

export function getMe(): Promise<Me> {
  return api<Me>("/api/me");
}

export function signIn(credentials: Credentials): Promise<Me> {
  return api<Me>("/api/auth/signin", { method: "POST", body: credentials, outsideSession: true });
}

export function signUp(credentials: Credentials): Promise<Me> {
  return api<Me>("/api/auth/signup", { method: "POST", body: credentials, outsideSession: true });
}

/** docs/spec.md → Frontend structure → Signed-in state → Sign-out. */
export const SIGN_OUT_TIMEOUT_MS = 10_000;

/** Only auth/signOut.ts calls this: it ends the session first. */
export function signOut(): Promise<void> {
  return api<void>("/api/auth/signout", {
    method: "POST",
    outsideSession: true,
    timeoutMs: SIGN_OUT_TIMEOUT_MS,
  });
}

export function getDemoAccounts(): Promise<DemoAccounts> {
  return api<DemoAccounts>("/api/demo-accounts");
}

export function getProgramNames(): Promise<ProgramName[]> {
  return api<ProgramName[]>("/api/program-names");
}

export function putDeclaredPrograms(names: string[]): Promise<Me> {
  return api<Me>("/api/me/declared-programs", { method: "PUT", body: { names } });
}
