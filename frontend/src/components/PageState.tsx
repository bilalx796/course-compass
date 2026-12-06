// Loading and error states (docs/spec.md → Frontend structure → Loading and errors on a page).

import { BAD_RESPONSE_MESSAGE, isApiError, isHandledElsewhere } from "../api/errors";

/** `inline`: inside a page that already has its `<main>` (Explore keeps its view switch). */
export function Loading({ inline = false }: { inline?: boolean }) {
  const Tag = inline ? "div" : "main";
  return (
    <Tag className="page-state" aria-busy="true">
      <p>Loading…</p>
    </Tag>
  );
}

export function ErrorState({
  error,
  onRetry,
  inline = false,
}: {
  error: unknown;
  onRetry: () => void;
  inline?: boolean;
}) {
  // stale and user_mismatch are never shown here (the account notice shows the latter).
  if (isHandledElsewhere(error)) return null;
  const message = isApiError(error) && error.message ? error.message : BAD_RESPONSE_MESSAGE;
  const Tag = inline ? "div" : "main";
  return (
    <Tag className="page-state" role="alert">
      <p>{message}</p>
      <button type="button" className="btn" onClick={onRetry}>
        Retry
      </button>
    </Tag>
  );
}
