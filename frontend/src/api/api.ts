// The one fetch wrapper (docs/spec.md → Stack, API → Conventions, Frontend structure).

import { cachedMe, currentGeneration, currentSignal } from "../auth/session";
import { ApiError, BAD_RESPONSE_MESSAGE, NETWORK_MESSAGE, staleError, timeoutError } from "./errors";
import type { ErrorBody } from "./types";

/** The step that sends the request. Mock mode swaps it before the first render. */
export type Transport = (path: string, init: RequestInit) => Promise<Response>;

let transport: Transport = (path, init) => fetch(path, init);

export function setTransport(next: Transport): void {
  transport = next;
}

export interface ApiOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /**
   * Sign-in, sign-up and sign-out: not tied to the session, so ending a session can't cancel or
   * drop them (Session isolation).
   */
  outsideSession?: boolean;
  /** Gives up after this long with a `timeout` ApiError (response and body). Sign-out sets it. */
  timeoutMs?: number;
  /**
   * A file download (the admin export): a successful response resolves to `Download`, its body as
   * sent and the Content-Disposition file name, instead of parsed JSON. Errors are as usual.
   */
  download?: boolean;
}

export interface Download {
  text: string;
  filename: string | null;
}

/** `attachment; filename="x.json"` → `x.json`. */
function filenameOf(disposition: string | null): string | null {
  const match = disposition ? /filename="([^"]+)"/.exec(disposition) : null;
  return match ? match[1] : null;
}

/**
 * The request's own abort signal (following the session's, if any) and an optional deadline.
 * `expired` rejects at the deadline, so racing it ends the wait even when the transport ignores
 * abort (a held mock response).
 */
function startDeadline(timeoutMs: number | undefined, sessionSignal: AbortSignal | undefined) {
  const controller = new AbortController();
  const forward = () => controller.abort();
  if (sessionSignal?.aborted) controller.abort();
  else sessionSignal?.addEventListener("abort", forward, { once: true });

  let timedOut = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const expired = new Promise<never>((_, reject) => {
    if (timeoutMs === undefined) return;
    timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
      reject(timeoutError());
    }, timeoutMs);
  });
  expired.catch(() => {}); // raced below; never an unhandled rejection

  return {
    signal: controller.signal,
    expired,
    timedOut: () => timedOut,
    stop: () => {
      clearTimeout(timer);
      sessionSignal?.removeEventListener("abort", forward);
    },
  };
}

// ---- the expected user (docs/spec.md → Frontend structure → Signed-in state → Expected user) -----

export const EXPECTED_USER_HEADER = "X-Compass-User";

/**
 * In-session requests that never carry X-Compass-User: `GET /api/me` (exempt on the server too,
 * backend/app/auth.py EXPECTED_USER_EXEMPT, with sign-out, which runs outside the session) and the
 * anonymous routes the frontend calls. Sign-in, sign-up and sign-out are `outsideSession`.
 */
const NO_EXPECTED_USER = new Set(["GET /api/me", "GET /api/demo-accounts", "GET /api/health"]);

/** The id of the user this tab shows, for a request that carries it; otherwise null. */
function expectedUser(path: string, options: ApiOptions): string | null {
  if (options.outsideSession) return null;
  const name = `${options.method ?? "GET"} ${path.split("?")[0]}`;
  if (NO_EXPECTED_USER.has(name)) return null;
  const me = cachedMe();
  return me === null ? null : String(me.id); // nothing loaded yet: no header, the server allows it
}

function isErrorBody(value: unknown): value is ErrorBody {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const error = (value as { error: unknown }).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof (error as { code?: unknown }).code === "string" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const inSession = !options.outsideSession;
  const generation = currentGeneration();
  const sessionSignal = inSession ? currentSignal() : undefined;
  const isCurrent = () => !inSession || generation === currentGeneration();
  const deadline = startDeadline(options.timeoutMs, sessionSignal);
  try {
    return await send<T>(path, options, deadline, sessionSignal, isCurrent);
  } finally {
    deadline.stop();
  }
}

async function send<T>(
  path: string,
  options: ApiOptions,
  deadline: ReturnType<typeof startDeadline>,
  sessionSignal: AbortSignal | undefined,
  isCurrent: () => boolean,
): Promise<T> {
  const headers: Record<string, string> = {
    "X-Compass-Client": "web",
    Accept: "application/json",
  };
  const user = expectedUser(path, options);
  if (user !== null) headers[EXPECTED_USER_HEADER] = user;
  let body: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await Promise.race([
      transport(path, {
        method: options.method ?? "GET",
        headers,
        body,
        credentials: "same-origin",
        signal: deadline.signal,
      }),
      deadline.expired,
    ]);
  } catch {
    if (!isCurrent() || sessionSignal?.aborted) throw staleError();
    if (deadline.timedOut()) throw timeoutError();
    throw new ApiError(0, "network", NETWORK_MESSAGE);
  }
  if (!isCurrent()) throw staleError();

  if (response.status === 204) return undefined as T;

  if (options.download && response.ok) {
    let text: string;
    try {
      text = await Promise.race([response.text(), deadline.expired]);
    } catch {
      if (!isCurrent()) throw staleError();
      if (deadline.timedOut()) throw timeoutError();
      throw new ApiError(0, "network", NETWORK_MESSAGE);
    }
    if (!isCurrent()) throw staleError();
    const download: Download = { text, filename: filenameOf(response.headers.get("Content-Disposition")) };
    return download as T;
  }

  let parsed: unknown;
  let isJson = true;
  try {
    parsed = await Promise.race([response.json(), deadline.expired]);
  } catch {
    isJson = false;
  }
  // Reading the body is async too: the session may have ended, or the deadline passed, meanwhile.
  if (!isCurrent()) throw staleError();
  if (deadline.timedOut()) throw timeoutError();

  if (response.ok) {
    if (!isJson) throw new ApiError(response.status, "bad_response", BAD_RESPONSE_MESSAGE);
    return parsed as T;
  }
  if (isJson && isErrorBody(parsed)) {
    const { code, message, fields } = parsed.error;
    throw new ApiError(response.status, code, message, fields);
  }
  throw new ApiError(response.status, "bad_response", BAD_RESPONSE_MESSAGE);
}
