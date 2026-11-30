// Loading and error states (docs/spec.md → Frontend structure → Loading and errors on a page).

import { BAD_RESPONSE_MESSAGE, isApiError } from "../api/errors";

export function Loading() {
  return (
    <main className="page-state" aria-busy="true">
      <p>Loading…</p>
    </main>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const message = isApiError(error) && error.message ? error.message : BAD_RESPONSE_MESSAGE;
  return (
    <main className="page-state" role="alert">
      <p>{message}</p>
      <button type="button" className="btn" onClick={onRetry}>
        Retry
      </button>
    </main>
  );
}
