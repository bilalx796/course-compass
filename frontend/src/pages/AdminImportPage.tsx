// /admin/imports/:id (docs/spec.md → Screens 8; Frontend structure → Step 7a): an import's progress,
// polled every 2 s. Success goes to its draft; failure offers Retry and Write rules by hand with the
// same inputs, and never with empty or made-up text.

import { useMutation } from "@tanstack/react-query";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { createDraft, startImport } from "../api/admin";
import { getCourse } from "../api/courses";
import { isApiError, isHandledElsewhere } from "../api/errors";
import type { ImportRow, ProgramForm } from "../api/types";
import { pastedText, readImportHandoff, TEXT_UNAVAILABLE, type ImportHandoff } from "../components/admin/importInputs";
import { useImport } from "../components/admin/queries";
import { STATUS_LABELS } from "../components/admin/status";
import { ErrorState, Loading } from "../components/PageState";
import { messageOf } from "../components/record/queries";

export function AdminImportPage() {
  const { id } = useParams();
  const importId = Number(id);
  return Number.isInteger(importId) && importId > 0 ? <ImportView key={importId} id={importId} /> : <NotFound />;
}

function NotFound() {
  return (
    <main className="page admin-page">
      <p className="notice" role="alert" data-testid="import-not-found">
        This import isn't available.
      </p>
      <Link className="btn" to="/admin">
        Admin programs
      </Link>
    </main>
  );
}

function subject(row: ImportRow): string {
  return row.kind === "program" ? `Program ${row.program_slug ?? ""}` : `Prerequisites of ${row.course_id ?? ""}`;
}

function ImportView({ id }: { id: number }) {
  const row = useImport(id);
  if (row.isPending) return <Loading />;
  if (!row.data) {
    if (isApiError(row.error) && row.error.status === 404) return <NotFound />;
    return <ErrorState error={row.error} onRetry={() => void row.refetch()} />;
  }
  if (row.data.status === "succeeded" && row.data.draft_version_id !== null) {
    return <Navigate to={`/admin/versions/${row.data.draft_version_id}`} replace />;
  }
  return (
    <main className="page admin-page">
      <header className="page-head">
        <h1>Import</h1>
      </header>
      <section className="card" data-testid="import" data-status={row.data.status}>
        <p>{subject(row.data)}</p>
        <p data-testid="import-status">
          <b>{STATUS_LABELS[row.data.status]}</b>
        </p>
        {row.data.status === "failed" && <Failed row={row.data} />}
      </section>
    </main>
  );
}

function Failed({ row }: { row: ImportRow }) {
  const location = useLocation();
  const navigate = useNavigate();
  const handoff = readImportHandoff(location.state);
  const text = pastedText(row, handoff);
  const form = (row.program_form as ProgramForm | null) ?? handoff?.program_form ?? null;
  // A prerequisite import needs only its course; a program import needs its form and the text.
  const available = row.kind === "prereq" ? row.course_id !== null : form !== null && text !== null;

  const retry = useMutation({
    mutationFn: () =>
      row.kind === "prereq"
        ? startImport({ kind: "prereq", course_id: row.course_id })
        : startImport({ kind: "program", program_form: { ...(form as ProgramForm) }, source_text: text as string }),
    onSuccess: (started) => {
      const state: ImportHandoff | undefined =
        row.kind === "program" ? { program_form: form as ProgramForm, source_text: text as string } : undefined;
      navigate(`/admin/imports/${started.id}`, { state });
    },
  });

  const byHand = useMutation({
    mutationFn: async () => {
      if (row.kind === "prereq") {
        const course = await getCourse(row.course_id as string);
        if (!course.requisites_text) throw new Error("This course has no requisites text.");
        return createDraft({ kind: "prereq", course_id: row.course_id, source_text: course.requisites_text });
      }
      return createDraft({ kind: "program", program_form: { ...(form as ProgramForm) }, source_text: text as string });
    },
    onSuccess: (draft) => navigate(`/admin/versions/${draft.id}`),
  });

  const failure = retry.error ?? byHand.error;
  const busy = retry.isPending || byHand.isPending;
  return (
    <div data-testid="import-failed">
      <p className="form-error" data-testid="import-error">
        {row.error}
      </p>
      <div className="add-actions">
        <button type="button" className="btn primary" disabled={!available || busy} onClick={() => retry.mutate()}>
          Retry
        </button>
        <button type="button" className="btn" disabled={!available || busy} onClick={() => byHand.mutate()}>
          Write rules by hand
        </button>
      </div>
      {!available && (
        <p className="muted" data-testid="text-unavailable">
          {TEXT_UNAVAILABLE}
        </p>
      )}
      {failure !== null && !isHandledElsewhere(failure) && (
        <p className="form-error" role="alert" data-testid="action-error">
          {failure instanceof Error && !isApiError(failure) ? failure.message : messageOf(failure)}
        </p>
      )}
    </div>
  );
}
