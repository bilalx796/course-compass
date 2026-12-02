// A prerequisite batch under its program (docs/spec.md → Step 7a): one line per import, refetched
// every 2 s while any is queued or running.

import { Link } from "react-router-dom";
import { isHandledElsewhere } from "../../api/errors";
import { messageOf } from "../record/queries";
import { useBatch } from "./queries";
import { STATUS_LABELS } from "./status";

export function BatchList({ batchId }: { batchId: string }) {
  const batch = useBatch(batchId);
  if (batch.isPending) return <p className="muted small">Loading the batch…</p>;
  if (batch.isError) {
    return isHandledElsewhere(batch.error) ? null : (
      <p className="form-error" role="alert">
        {messageOf(batch.error)}{" "}
        <button type="button" className="btn small" onClick={() => void batch.refetch()}>
          Retry
        </button>
      </p>
    );
  }
  return (
    <ul className="batch-list" data-testid="batch-list">
      {batch.data.map((row) => (
        <li key={row.id} data-import-id={row.id} data-status={row.status}>
          <span>{row.course_id}</span> · <span data-testid="batch-status">{STATUS_LABELS[row.status]}</span>
          {" · "}
          {row.draft_version_id !== null ? (
            <Link to={`/admin/versions/${row.draft_version_id}`}>Draft</Link>
          ) : (
            <Link to={`/admin/imports/${row.id}`}>Import</Link>
          )}
        </li>
      ))}
    </ul>
  );
}
