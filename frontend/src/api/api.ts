// The one fetch wrapper (docs/spec.md → Stack, API → Conventions, Frontend structure).

import { currentGeneration, currentSignal } from "../auth/session";
import { ApiError, BAD_RESPONSE_MESSAGE, NETWORK_MESSAGE, staleError } from "./errors";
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
  const signal = inSession ? currentSignal() : undefined;
  const isCurrent = () => !inSession || generation === currentGeneration();

  const headers: Record<string, string> = {
    "X-Compass-Client": "web",
    Accept: "application/json",
  };
  let body: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await transport(path, {
      method: options.method ?? "GET",
      headers,
      body,
      credentials: "same-origin",
      signal,
    });
  } catch {
    if (!isCurrent() || signal?.aborted) throw staleError();
    throw new ApiError(0, "network", NETWORK_MESSAGE);
  }
  if (!isCurrent()) throw staleError();

  if (response.status === 204) return undefined as T;

  let parsed: unknown;
  let isJson = true;
  try {
    parsed = await response.json();
  } catch {
    isJson = false;
  }
  // Reading the body is async too: the session may have ended meanwhile.
  if (!isCurrent()) throw staleError();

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
