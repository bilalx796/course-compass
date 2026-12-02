// Screen 7, Admin: programs (docs/spec.md → Screens; Frontend structure → Step 7a). Starts imports,
// hand-written drafts, drafts copied from the published version, and prerequisite batches.

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { createDraft, getVersion, startImport, startPrereqBatch } from "../api/admin";
import { isHandledElsewhere } from "../api/errors";
import type { AdminProgram, CourseSearchResult, ProgramForm } from "../api/types";
import { queryClient } from "../auth/session";
import { BatchList } from "../components/admin/BatchList";
import type { ImportHandoff } from "../components/admin/importInputs";
import { ProgramFormView } from "../components/admin/ProgramFormView";
import { fetchPublishedId, publishedKey, useAdminPrograms, versionKey } from "../components/admin/queries";
import { ErrorState, Loading } from "../components/PageState";
import { CoursePicker } from "../components/record/CoursePicker";
import { messageOf } from "../components/record/queries";

function errorText(error: unknown): string | null {
  return isHandledElsewhere(error) ? null : messageOf(error);
}

/** The version to prefill the form from: the published one, else the newest draft. */
async function prefillFor(program: AdminProgram): Promise<ProgramForm> {
  const blank: ProgramForm = {
    slug: program.slug, name: program.name, declared_name: "", type: program.type ?? "major",
    catalog_year: "", source_url: "", scope_note: "",
  };
  let id: number | null = null;
  if (program.published_version !== null) {
    id = await queryClient.fetchQuery({ queryKey: publishedKey(program.slug), queryFn: () => fetchPublishedId(program.slug) });
  }
  if (id === null && program.drafts.length > 0) {
    id = [...program.drafts].sort((a, b) => b.version - a.version)[0].id;
  }
  if (id === null) return blank;
  const versionId = id;
  const detail = await queryClient.fetchQuery({ queryKey: versionKey(versionId), queryFn: () => getVersion(versionId) });
  const fromDoc = (detail.document as { program?: Partial<ProgramForm> }).program ?? {};
  return { ...blank, ...fromDoc, scope_note: fromDoc.scope_note ?? "" };
}

type Mode = "import" | "hand";

function ProgramRow({ program }: { program: AdminProgram }) {
  const navigate = useNavigate();
  const [mode, setMode] = useState<Mode | null>(null);
  const [initial, setInitial] = useState<ProgramForm | null>(null);
  const [batchId, setBatchId] = useState<string | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);
  const hasVersion = program.published_version !== null || program.drafts.length > 0;

  const open = useMutation({
    mutationFn: (next: Mode) => prefillFor(program).then((form) => ({ next, form })),
    onSuccess: ({ next, form }) => {
      setRowError(null);
      setInitial(form);
      setMode(next);
    },
    onError: (error) => setRowError(errorText(error)),
  });

  const submit = useMutation({
    mutationFn: async ({ form, text }: { form: ProgramForm; text: string }) => {
      if (mode === "import") {
        const started = await startImport({ kind: "program", program_form: { ...form }, source_text: text });
        return { to: `/admin/imports/${started.id}`, state: { program_form: form, source_text: text } satisfies ImportHandoff };
      }
      const draft = await createDraft({ kind: "program", program_form: { ...form }, source_text: text });
      return { to: `/admin/versions/${draft.id}`, state: undefined };
    },
    onSuccess: ({ to, state }) => navigate(to, { state }),
  });

  const fromPublished = useMutation({
    mutationFn: async () => {
      const id = await queryClient.fetchQuery({ queryKey: publishedKey(program.slug), queryFn: () => fetchPublishedId(program.slug) });
      if (id === null) throw new Error("No published version.");
      const detail = await queryClient.fetchQuery({ queryKey: versionKey(id), queryFn: () => getVersion(id) });
      const programBlock = (detail.document as { program?: Record<string, unknown> }).program ?? {};
      return createDraft({ kind: "program", program_form: programBlock, source_text: detail.source_text, from_version_id: id });
    },
    onSuccess: (draft) => navigate(`/admin/versions/${draft.id}`),
    onError: (error) => setRowError(errorText(error)),
  });

  const batch = useMutation({
    mutationFn: () => startPrereqBatch(program.slug),
    onSuccess: (started) => {
      setRowError(null);
      setBatchId(started.batch_id);
    },
    onError: (error) => setRowError(errorText(error)),
  });

  const busy = open.isPending || fromPublished.isPending || batch.isPending;

  return (
    <li className="card admin-program" data-slug={program.slug}>
      <div className="req-head">
        <h2>{program.name}</h2>
        <span className="muted small">{program.type ?? ""}</span>
      </div>
      <p data-testid="published">
        {program.published_version !== null ? `Published: v${program.published_version}` : "Not published"}
      </p>
      {program.drafts.length > 0 && (
        <ul className="draft-list" data-testid="drafts">
          {program.drafts.map((draft) => (
            <li key={draft.id}>
              <Link to={`/admin/versions/${draft.id}`}>Draft v{draft.version}</Link>{" "}
              · {draft.created_at.slice(0, 10)} · {draft.error_count} {draft.error_count === 1 ? "error" : "errors"}
            </li>
          ))}
        </ul>
      )}
      <div className="card-actions">
        <button type="button" className="btn" disabled={busy} onClick={() => open.mutate("import")} data-testid="open-import">
          Import from Guide text
        </button>
        <button type="button" className="btn" disabled={busy} onClick={() => open.mutate("hand")} data-testid="open-hand">
          Write by hand
        </button>
        {program.published_version !== null && (
          <button type="button" className="btn" disabled={busy} onClick={() => fromPublished.mutate()} data-testid="from-published">
            New draft from published
          </button>
        )}
        <button type="button" className="btn" disabled={busy} onClick={() => batch.mutate()} data-testid="draft-prereqs">
          Draft prerequisites
        </button>
      </div>
      {rowError && (
        <p className="form-error" role="alert" data-testid="row-error">
          {rowError}
        </p>
      )}
      {mode && initial && (
        <ProgramFormView
          key={mode}
          initial={initial}
          slugLocked={hasVersion}
          submitLabel={mode === "import" ? "Start import" : "Create draft"}
          pending={submit.isPending}
          error={submit.isError ? errorText(submit.error) : null}
          onSubmit={(form, text) => submit.mutate({ form, text })}
          onCancel={() => setMode(null)}
        />
      )}
      {batchId && <BatchList batchId={batchId} />}
    </li>
  );
}

function PrereqImport() {
  const navigate = useNavigate();
  const [course, setCourse] = useState<CourseSearchResult | null>(null);
  const start = useMutation({
    mutationFn: (courseId: string) => startImport({ kind: "prereq", course_id: courseId }),
    onSuccess: (started) => navigate(`/admin/imports/${started.id}`),
  });
  return (
    <section className="card" data-testid="prereq-import">
      <h2>Import a course's prerequisites</h2>
      <CoursePicker onPick={setCourse} />
      {course && (
        <p>
          <b data-testid="picked-course">{course.code}</b> {course.title}{" "}
          <button type="button" className="btn primary" disabled={start.isPending} onClick={() => start.mutate(course.course_id)}>
            Start import
          </button>
        </p>
      )}
      {start.isError && errorText(start.error) && (
        <p className="form-error" role="alert">
          {errorText(start.error)}
        </p>
      )}
    </section>
  );
}

export function AdminProgramsPage() {
  const programs = useAdminPrograms();
  if (programs.isPending) return <Loading />;
  if (!programs.data) return <ErrorState error={programs.error} onRetry={() => void programs.refetch()} />;
  return (
    <main className="page admin-page">
      <header className="page-head">
        <h1>Programs</h1>
      </header>
      <PrereqImport />
      <ul className="admin-programs" data-testid="admin-programs">
        {programs.data.map((program) => (
          <ProgramRow key={program.slug} program={program} />
        ))}
      </ul>
    </main>
  );
}
