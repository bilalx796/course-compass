// Screen 2, My record (docs/spec.md → Screens → What each screen shows; Frontend structure → Step 2).

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getRecord } from "../api/record";
import type { RecordEntry } from "../api/types";
import { useMe } from "../auth/useMe";
import { ErrorState, Loading } from "../components/PageState";
import { DeclaredPrograms } from "../components/record/DeclaredPrograms";
import { PasteCourses } from "../components/record/PasteCourses";
import { RecordForm } from "../components/record/RecordForm";
import { RecordTable } from "../components/record/RecordTable";
import { formatCredits, RECORD_KEY } from "../components/record/queries";

export function RecordPage() {
  const me = useMe();
  const record = useQuery({ queryKey: RECORD_KEY, queryFn: getRecord });
  const [editing, setEditing] = useState<RecordEntry | null>(null);
  const [addKey, setAddKey] = useState(0); // a new key clears the add form after a success
  const [pasting, setPasting] = useState(false); // Add several courses (Step 2b)

  if (record.isPending) return <Loading />;
  if (!record.data) return <ErrorState error={record.error} onRetry={() => void record.refetch()} />;

  const { entries, credits_entered } = record.data;
  return (
    <main className="page record-page">
      <header className="page-head">
        <div>
          <h1>Academic Record</h1>
          <p className="muted">
            Add the courses you've completed or are taking now. Only you can see this.
          </p>
        </div>
        <div className="head-actions">
          {!pasting && (
            <button type="button" className="btn" onClick={() => setPasting(true)} data-testid="open-paste">
              Add several courses
            </button>
          )}
          <Link className="btn primary" to="/audit">
            Run my audit →
          </Link>
        </div>
      </header>

      <p className="summary" data-testid="record-summary">
        Credits entered: {formatCredits(credits_entered.completed)} completed ·{" "}
        {formatCredits(credits_entered.in_progress)} in progress
        <span className="muted"> · Courses on record: {entries.length}</span>
      </p>

      {pasting && <PasteCourses onClose={() => setPasting(false)} />}

      <div className="record-grid">
        <section className="card">
          <h2>Courses</h2>
          <RecordTable entries={entries} onEdit={setEditing} />
        </section>
        <div className="record-side">
          {editing ? (
            <RecordForm
              key={`edit-${editing.id}`}
              mode="edit"
              entry={editing}
              onDone={() => setEditing(null)}
            />
          ) : (
            <RecordForm key={`add-${addKey}`} mode="add" onDone={() => setAddKey((k) => k + 1)} />
          )}
          {me.data && <DeclaredPrograms me={me.data} />}
        </div>
      </div>
    </main>
  );
}
