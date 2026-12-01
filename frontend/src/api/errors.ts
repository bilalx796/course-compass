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
