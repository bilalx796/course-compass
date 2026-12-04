// Screen 8, Admin: rule review (docs/spec.md → Screens; AI pipeline → Review screen; Frontend
// structure → Step 7b). The engine's checks decide; this page shows them, saves the document,
// and approves only what the API accepts.

import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useBlocker, useNavigate, useParams } from "react-router-dom";
import { approveVersion, discardVersion, exportVersion, saveDraft } from "../api/admin";
import { isApiError, isHandledElsewhere } from "../api/errors";
import type { OverlapWarning, RuleError, TestAudit, UnsureItem, VersionDetail } from "../api/types";
import { queryClient } from "../auth/session";
import { Checks, ImportDetails, SourceView, TestAuditView } from "../components/admin/ReviewParts";
import { ADMIN_PROGRAMS_KEY, publishedKey, useVersion, versionKey } from "../components/admin/queries";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ErrorState, Loading } from "../components/PageState";
import { messageOf } from "../components/record/queries";

export const LEAVE_PROMPT = "You have unsaved changes in this draft. Leave anyway?";

const STATUS_LABELS: Record<VersionDetail["row"]["status"], string> = {
  draft: "Draft",
  published: "Published",
  superseded: "Superseded",
  discarded: "Discarded",
};

const format = (document: unknown) => JSON.stringify(document, null, 2);

function errorText(error: unknown): string | null {
  return isHandledElsewhere(error) ? null : messageOf(error);
}

function titleOf(detail: VersionDetail): string {
  const doc = detail.document as { program?: { name?: unknown }; course?: unknown };
  if (detail.row.kind === "program") return String(doc.program?.name ?? detail.row.program_slug ?? "");
  return String(doc.course ?? detail.row.course_id ?? "");
}

function save(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function Review({ detail }: { detail: VersionDetail }) {
  const navigate = useNavigate();
  const { row } = detail;
  const isDraft = row.status === "draft";
  const errors = detail.validation.errors as unknown as RuleError[];
  const unsure = detail.validation.unsure as unknown as UnsureItem[];
  const warnings = detail.validation.warnings as unknown as OverlapWarning[];
  const fresh = format(detail.document);

  // The text area: formatted on load and after a save, never while typing.
  const [text, setText] = useState(fresh);
  const [baseline, setBaseline] = useState(fresh);
  const [parseError, setParseError] = useState<string | null>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const leavingOnPurpose = useRef(false);

  useEffect(() => {
    // A refetch: unedited text follows the server; edits are kept.
    setText((current) => (current === baseline ? fresh : current));
    setBaseline(fresh);
    // Only current warning keys stay ticked, so a new warning starts unticked.
    const keys = new Set(warnings.map((w) => w.key));
    setTicked((current) => new Set([...current].filter((key) => keys.has(key))));
  }, [detail]);

  const dirty = isDraft && text !== baseline;
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !leavingOnPurpose.current && currentLocation.pathname !== nextLocation.pathname,
  );
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const refresh = async () => {
    void queryClient.invalidateQueries({ queryKey: ADMIN_PROGRAMS_KEY });
    if (row.program_slug) void queryClient.invalidateQueries({ queryKey: publishedKey(row.program_slug) });
    await queryClient.invalidateQueries({ queryKey: versionKey(row.id) });
  };

  const saveMutation = useMutation({
    mutationFn: async (document: unknown) => {
      await saveDraft(row.id, document, detail.source_text);
      return document;
    },
    onSuccess: async (document) => {
      const formatted = format(document);
      setText(formatted);
      setBaseline(formatted);
      await refresh();
    },
  });
  const approve = useMutation({
    mutationFn: () => approveVersion(row.id, warnings.map((w) => w.key).filter((key) => ticked.has(key))),
    onSuccess: refresh,
  });
  const discard = useMutation({
    mutationFn: () => discardVersion(row.id),
    onSuccess: () => {
      void refresh();
      leavingOnPurpose.current = true;
      setConfirmDiscard(false);
      navigate("/admin");
    },
    onError: (error) => {
      if (isHandledElsewhere(error)) setConfirmDiscard(false);
    },
  });
  const exportFile = useMutation({
    mutationFn: () => exportVersion(row.id),
    onSuccess: (file) => save(file.text, file.filename ?? `rule-version-${row.id}.json`),
  });

  function onSave() {
    let document: unknown;
    try {
      document = JSON.parse(text);
    } catch (error) {
      setParseError(`Not valid JSON: ${error instanceof Error ? error.message : String(error)}`);
      return;
    }
    setParseError(null);
    saveMutation.mutate(document);
  }

  const busy = saveMutation.isPending || approve.isPending || discard.isPending || exportFile.isPending;
  const allTicked = warnings.every((w) => ticked.has(w.key));
  const canApprove = !busy && !dirty && errors.length === 0 && allTicked;
  const actionError = [saveMutation, approve, exportFile]
    .map((m) => (m.isError ? errorText(m.error) : null))
    .find((message) => message !== null) ?? null;

  return (
    <main className="page admin-review">
      <p>
        <Link to="/admin">← Admin programs</Link>
      </p>
      <h1>Rule Review</h1>
      <header className="page-head review-head">
        <h2 data-testid="review-title">{titleOf(detail)}</h2>
        <span className="muted" data-testid="review-version">
          v{row.version}
        </span>{" "}
        <span className={`badge review-status review-${row.status}`} data-testid="review-status" data-status={row.status}>
          {STATUS_LABELS[row.status]}
        </span>
        <p className="muted small" data-testid="review-origin">
          {row.created_from_import_id !== null ? (
            <Link to={`/admin/imports/${row.created_from_import_id}`}>From import #{row.created_from_import_id}</Link>
          ) : (
            "Written by hand"
          )}
        </p>
      </header>

      <div className="card-actions" data-testid="review-actions">
        {isDraft && (
          <>
            <button type="button" className="btn" disabled={busy || !dirty} onClick={onSave} data-testid="save">
              Save
            </button>
            <button type="button" className="btn primary" disabled={!canApprove} onClick={() => approve.mutate()} data-testid="approve">
              Approve and publish
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => {
                discard.reset();
                setConfirmDiscard(true);
              }}
              data-testid="discard"
            >
              Discard
            </button>
            <ConfirmDialog
              open={confirmDiscard}
              title="Discard this draft?"
              text={`Are you sure you want to discard draft v${row.version} of ${titleOf(detail)}? This can't be undone.`}
              confirmLabel="Discard draft"
              pendingLabel="Discarding…"
              pending={discard.isPending}
              error={discard.isError ? errorText(discard.error) : null}
              onConfirm={() => discard.mutate()}
              onCancel={() => setConfirmDiscard(false)}
              testId="discard-confirm"
            />
          </>
        )}
        {row.status === "published" && (
          <button type="button" className="btn" disabled={busy} onClick={() => exportFile.mutate()} data-testid="export">
            Export
          </button>
        )}
      </div>
      {isDraft && !canApprove && !busy && (
        <p className="muted small" data-testid="approve-hint">
          {dirty
            ? "Save your edits before approving."
            : errors.length > 0
              ? "Fix the validation errors before approving."
              : "Confirm each highlighted rule before approving."}
        </p>
      )}
      {(parseError ?? actionError) && (
        <p className="form-error" role="alert" data-testid="action-error">
          {parseError ?? actionError}
        </p>
      )}
      <ConfirmDialog
        open={blocker.state === "blocked"}
        title="Leave without saving?"
        text={LEAVE_PROMPT}
        confirmLabel="Leave"
        onConfirm={() => blocker.proceed?.()}
        onCancel={() => blocker.reset?.()}
        testId="leave-prompt"
      />

      <Checks
        errors={errors}
        unsure={unsure}
        warnings={warnings}
        ticked={ticked}
        canTick={isDraft}
        onTick={(key, on) =>
          setTicked((current) => {
            const next = new Set(current);
            if (on) next.add(key);
            else next.delete(key);
            return next;
          })
        }
      />
      {detail.test_audit !== null && (
        <TestAuditView testAudit={detail.test_audit as unknown as TestAudit} demo={detail.demo_audits} />
      )}

      <div className="review-columns">
        <section className="card">
          <h2>Source text</h2>
          <SourceView highlights={detail.highlights} />
        </section>
        <section className="card">
          <h2>Document</h2>
          {isDraft ? (
            <textarea
              className="review-json"
              aria-label="Document JSON"
              spellCheck={false}
              value={text}
              disabled={busy}
              onChange={(event) => setText(event.target.value)}
              data-testid="document"
            />
          ) : (
            <pre className="review-pre" data-testid="document-readonly">
              {fresh}
            </pre>
          )}
        </section>
      </div>
      {detail.import && <ImportDetails row={detail.import} />}
    </main>
  );
}

export function AdminReviewPage() {
  const { id } = useParams();
  const versionId = /^\d+$/.test(id ?? "") ? Number(id) : null;
  const version = useVersion(versionId);
  const notFound = versionId === null || (isApiError(version.error) && version.error.status === 404);
  if (notFound) {
    return (
      <main className="page-state" role="alert" data-testid="not-found">
        <p>Not found.</p>
        <Link to="/admin">Admin programs</Link>
      </main>
    );
  }
  if (version.isPending) return <Loading />;
  if (!version.data) return <ErrorState error={version.error} onRetry={() => void version.refetch()} />;
  return <Review key={version.data.row.id} detail={version.data} />;
}
