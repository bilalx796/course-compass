// The entries table (docs/spec.md → Frontend structure → Step 2 → My record).

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { isApiError, isHandledElsewhere } from "../../api/errors";
import { deleteEntry } from "../../api/record";
import type { RecordEntry } from "../../api/types";
import { formatCredits, invalidateAfterRecordWrite, messageOf } from "./queries";

const ALL = "all";

export function RecordTable({
  entries,
  onEdit,
}: {
  entries: RecordEntry[];
  onEdit: (entry: RecordEntry) => void;
}) {
  const [filter, setFilter] = useState(ALL);

  if (entries.length === 0) {
    return <p className="muted" data-testid="record-empty">No courses yet. Add your first one below.</p>;
  }

  // Newest term first: the API's order (by term), reversed.
  const newestFirst = [...entries].reverse();
  const terms: { term: string; name: string }[] = [];
  for (const entry of newestFirst) {
    if (!terms.some((t) => t.term === entry.term)) terms.push({ term: entry.term, name: entry.term_name });
  }
  // A filter for a term that no longer has entries shows all terms.
  const active = filter !== ALL && terms.some((t) => t.term === filter) ? filter : ALL;
  const shown = active === ALL ? newestFirst : newestFirst.filter((e) => e.term === active);

  return (
    <div className="record-table">
      <label className="field inline-field">
        <span>Term</span>
        <select
          name="term-filter"
          value={active}
          onChange={(event) => setFilter(event.target.value)}
        >
          <option value={ALL}>All terms</option>
          {terms.map((t) => (
            <option key={t.term} value={t.term}>
              {t.name}
            </option>
          ))}
        </select>
      </label>
      <table data-testid="record-table">
        <thead>
          <tr>
            <th>Course</th>
            <th>Title</th>
            <th>Cr</th>
            <th>Term</th>
            <th>Grade</th>
            <th>Status</th>
            <th aria-label="Actions" />
          </tr>
        </thead>
        <tbody>
          {shown.map((entry) => (
            <Row key={entry.id} entry={entry} onEdit={() => onEdit(entry)} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Row({ entry, onEdit }: { entry: RecordEntry; onEdit: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = useMutation({
    mutationFn: () => deleteEntry(entry.id),
    onSuccess: () => invalidateAfterRecordWrite(),
    onError: (caught) => {
      if (isHandledElsewhere(caught)) return; // stale, or user_mismatch (the account notice)
      // Already gone (deleted elsewhere): counts as deleted; the record is refetched either way.
      if (isApiError(caught) && caught.status === 404) {
        invalidateAfterRecordWrite();
        return;
      }
      setConfirming(false);
      setError(messageOf(caught));
    },
  });

  return (
    <tr data-entry-id={entry.id} data-code={entry.code}>
      <td><b>{entry.code}</b></td>
      <td>{entry.title}</td>
      <td>{formatCredits(entry.credits)}</td>
      <td>{entry.term_name}</td>
      <td>{entry.grade ?? "—"}</td>
      <td>{entry.status === "completed" ? "✓ Completed" : "◔ In progress"}</td>
      <td className="row-actions">
        {confirming ? (
          // The question may wrap; the two buttons stay together (styles/global.css).
          <span className="confirm">
            <span>
              Delete {entry.code}, {entry.term_name}?
            </span>{" "}
            <span className="confirm-buttons">
              <button
                type="button"
                className="btn"
                disabled={remove.isPending}
                onClick={() => {
                  setError(null);
                  remove.mutate();
                }}
              >
                Yes
              </button>{" "}
              <button type="button" className="btn" onClick={() => setConfirming(false)}>
                No
              </button>
            </span>
          </span>
        ) : (
          <>
            <button type="button" className="btn" onClick={onEdit}>
              Edit
            </button>{" "}
            <button type="button" className="btn" onClick={() => setConfirming(true)}>
              Delete
            </button>
          </>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
      </td>
    </tr>
  );
}
