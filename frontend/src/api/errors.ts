// The one error type every failed request throws (docs/spec.md → Frontend structure → api.ts errors).

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields?: Record<string, string>;

  constructor(status: number, code: string, message: string, fields?: Record<string, string>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/** A response from an older session. Never cached, shown, retried, and never ends a session. */
export function isStale(error: unknown): boolean {
  return isApiError(error) && error.code === "stale";
}

/**
 * 409 `user_mismatch`: the request carried a user other than the session's (another tab signed in
 * as someone else). The global handler starts the account check; pages never show it themselves
 * (docs/spec.md → Frontend structure → Signed-in state → Expected user).
 */
export const USER_MISMATCH = "user_mismatch";

export function isUserMismatch(error: unknown): boolean {
  return isApiError(error) && error.code === USER_MISMATCH;
}

/**
 * Errors a page or form never shows in its own error spot: `stale` (an old session's answer) and
 * `user_mismatch` (the global notice shows it). Check this first in every page and form handler.
 */
export function isHandledElsewhere(error: unknown): boolean {
  return isStale(error) || isUserMismatch(error);
}

export const BAD_RESPONSE_MESSAGE = "Something went wrong. Try again.";
export const NETWORK_MESSAGE = "Can't reach Course Compass. Check your connection.";

export const TIMEOUT_MESSAGE = "Course Compass took too long to answer. Try again.";

export function timeoutError(): ApiError {
  return new ApiError(0, "timeout", TIMEOUT_MESSAGE);
}

export function staleError(): ApiError {
  // status 0 so a stale 401 never looks like a 401.
  return new ApiError(0, "stale", "");
}
