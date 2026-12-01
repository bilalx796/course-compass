// The mock transport: answers from fixtures with real Response objects, error bodies included
// (docs/spec.md → Frontend structure → Dev server and mock mode). It doesn't copy the API's
// validation rules; those are tested against the real API.

import type { Transport } from "../api/api";
import type { ErrorBody } from "../api/types";
import { demoAccounts, MOCK_MARKER, MOCK_USERS, toMe, type MockUser } from "./fixtures";

const LATENCY_MS = 150;
const SESSION_KEY = "cc-mock-session"; // sessionStorage: survives a reload, per tab

const users: MockUser[] = [...MOCK_USERS];
let nextId = 1000;

// ---- the mock's session ------------------------------------------------------------------------

function sessionUser(): MockUser | null {
  const id = Number(sessionStorage.getItem(SESSION_KEY));
  return users.find((user) => user.id === id) ?? null;
}

function setSession(user: MockUser | null): void {
  if (user) sessionStorage.setItem(SESSION_KEY, String(user.id));
  else sessionStorage.removeItem(SESSION_KEY);
}

function restoreSession(value: string | null): void {
  if (value === null) sessionStorage.removeItem(SESSION_KEY);
  else sessionStorage.setItem(SESSION_KEY, value);
}

export function expireSession(): void {
  setSession(null);
}

export function switchUser(username: string): void {
  const user = users.find((candidate) => candidate.username === username);
  if (!user) throw new Error(`No mock user ${username}`);
  setSession(user);
}

// ---- responses ---------------------------------------------------------------------------------

const HEADERS = { "Content-Type": "application/json", "X-Mock": MOCK_MARKER };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: HEADERS });
}

function error(status: number, code: string, message: string): Response {
  return json(status, { error: { code, message } } satisfies ErrorBody);
}

function noContent(): Response {
  return new Response(null, { status: 204, headers: { "X-Mock": MOCK_MARKER } });
}

function readCredentials(init: RequestInit): { username: string; password: string } {
  try {
    const body = JSON.parse(String(init.body ?? "{}")) as Record<string, unknown>;
    return { username: String(body.username ?? ""), password: String(body.password ?? "") };
  } catch {
    return { username: "", password: "" };
  }
}

/** Answers a request as the mock's session is now. */
function answer(name: string, init: RequestInit): Response {
  switch (name) {
    case "POST /api/auth/signin": {
      const { username, password } = readCredentials(init);
      const user = users.find((u) => u.username === username && u.password === password);
      if (!user) return error(401, "wrong_credentials", "Wrong username or password.");
      setSession(user);
      return json(200, toMe(user));
    }
    case "POST /api/auth/signup": {
      const { username, password } = readCredentials(init);
      if (users.some((u) => u.username === username)) {
        return error(409, "username_taken", "That username is taken.");
      }
      const user: MockUser = {
        id: nextId++,
        username,
        role: "student",
        declared_programs: [],
        is_demo: false,
        password,
        note: `${MOCK_MARKER}: signed up in mock mode`,
      };
      users.push(user);
      setSession(user);
      return json(201, toMe(user));
    }
    case "POST /api/auth/signout":
      setSession(null);
      return noContent();
    case "GET /api/demo-accounts":
      return json(200, demoAccounts(users));
    case "GET /api/me": {
      const user = sessionUser();
      return user ? json(200, toMe(user)) : error(401, "not_signed_in", "Please sign in.");
    }
    default:
      return error(404, "not_found", `Not mocked yet: ${name}`);
  }
}

// ---- holding responses (for the session checks) ------------------------------------------------

const requested: string[] = []; // every request received, by name, oldest first

export function requests(): string[] {
  return [...requested];
}

const holds: string[] = []; // names whose next request is held
const held: { name: string; deliver: () => void }[] = [];

export function hold(name: string): void {
  holds.push(name);
}

/** With a name: the oldest held response for it. Without: every held response, oldest first. */
export function release(name?: string): void {
  if (name === undefined) {
    held.splice(0).forEach((entry) => entry.deliver());
    return;
  }
  const index = held.findIndex((entry) => entry.name === name);
  if (index >= 0) held.splice(index, 1)[0].deliver();
}

// ---- the transport -----------------------------------------------------------------------------

function abortError(): DOMException {
  return new DOMException("The request was aborted.", "AbortError");
}

export const mockTransport: Transport = (path, init) => {
  const url = new URL(path, window.location.origin);
  const name = `${(init.method ?? "GET").toUpperCase()} ${url.pathname}`;
  const signal = init.signal ?? undefined;
  requested.push(name);

  const holdIndex = holds.indexOf(name);
  if (holdIndex >= 0) {
    holds.splice(holdIndex, 1);
    // Answered now, delivered on release. Its session change (sign-in, sign-out) waits for the
    // release too, as a real cookie does. A held response ignores abort, like one already on
    // its way.
    const before = sessionStorage.getItem(SESSION_KEY);
    const response = answer(name, init);
    const after = sessionStorage.getItem(SESSION_KEY);
    restoreSession(before);
    return new Promise((resolve) =>
      held.push({
        name,
        deliver: () => {
          if (after !== before) restoreSession(after);
          resolve(response);
        },
      }),
    );
  }

  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve(answer(name, init));
    }, LATENCY_MS);
    function onAbort() {
      clearTimeout(timer);
      reject(abortError());
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
};
