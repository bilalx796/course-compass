// The plan editor (docs/spec.md → Frontend structure → Step 5). The plan lives in React state;
// only *Save* sends a create or update. Leaving with unsaved changes asks first.

import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useBlocker, useNavigate } from "react-router-dom";
import { ConfirmDialog } from "../ConfirmDialog";
import { PenIcon } from "../Icons";
import { isApiError, isHandledElsewhere } from "../../api/errors";
import { createPlan, deletePlan, updatePlan } from "../../api/plans";
import { queryClient } from "../../auth/session";
import { formatTerm, upcomingTerms } from "../../lib/terms";
import { usePrograms } from "../audit/queries";
import { formatCredits, messageOf } from "../record/queries";
import { AddCourse } from "./AddCourse";
import {
  defaultName,
  draftFromPlan,
  emptyDraft,
  MAX_EXTRA_PROGRAMS,
  MAX_TERMS,
  planIn,
  projectBody,
  sameContent,
  sortedTerms,
  type DraftEntry,
  type PlanDraft,
} from "./draft";
import { ImpactPanel } from "./ImpactPanel";
import { prereqText } from "./labels";
import { PLANS_KEY, planKey, useCourseFacts, usePlans, useProjection } from "./queries";

export const LEAVE_PROMPT = "You have unsaved changes in this plan. Leave anyway?";
export const STARTED_NOTICE = "This term has started. Move these courses to your record.";
export const ADVISOR_LINE = "Draft from the advisor · your real record is unchanged.";

export interface DeclaredProgram {
  slug: string;
  name: string;
}

function saveErrors(error: unknown): string[] {
  if (isHandledElsewhere(error)) return [];
  if (isApiError(error) && error.status === 422 && error.fields && Object.keys(error.fields).length > 0) {
    return Object.values(error.fields);
  }
  return [messageOf(error)];
}

function PlanSwitcher({ savedId, onGo }: { savedId: number | null; onGo: (to: string) => void }) {
  const plans = usePlans();
  if (plans.isError && !isHandledElsewhere(plans.error)) {
    return (
      <span className="local-error" role="alert" data-testid="plans-error">
        <span className="form-error">{messageOf(plans.error)}</span>{" "}
        <button type="button" className="btn" onClick={() => void plans.refetch()}>
          Retry
        </button>
      </span>
    );
  }
  return (
    <select
      name="plan"
      data-testid="plan-switcher"
      value={savedId === null ? "new" : String(savedId)}
      onChange={(event) => onGo(event.target.value === "new" ? "/planner" : `/planner/${event.target.value}`)}
    >
      <option value="new">New plan</option>
      {savedId !== null && !plans.data?.some((p) => p.id === savedId) && <option value={savedId}>Plan {savedId}</option>}
      {plans.data?.map((plan) => (
        <option key={plan.id} value={plan.id}>
          {plan.name}
        </option>
      ))}
    </select>
  );
}

export function PlanEditor({
  initial,
  savedId,
  declared,
  kept,
}: {
  initial: PlanDraft;
  savedId: number | null;
  declared: DeclaredProgram[];
  /** The extras kept from a hand-off that had more than 3 (for the notice), else null. */
  kept: string[] | null;
}) {
  const navigate = useNavigate();
  const programs = usePrograms();
  const plans = usePlans();
  const [draft, setDraft] = useState(initial);
  // A new plan's baseline is an empty plan with its default name; a saved plan's, its saved version.
  const [baseline, setBaseline] = useState<PlanDraft>(savedId === null ? emptyDraft(initial.name) : initial);
  const [errors, setErrors] = useState<string[]>([]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [notice, setNotice] = useState(kept);
  const leavingOnPurpose = useRef(false);

  const dirty = !sameContent(draft, baseline);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !leavingOnPurpose.current && currentLocation.pathname !== nextLocation.pathname,
  );
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = ""; // the browser shows its own prompt
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  /** Navigation the page itself starts after a save or delete: never prompts. */
  function leave(to: string) {
    leavingOnPurpose.current = true;
    navigate(to, { replace: true });
  }

  const projection = useProjection(projectBody(draft));
  const missing = [...new Set(draft.entries.filter((e) => !e.code || !e.title).map((e) => e.course_id))];
  const facts = useCourseFacts(missing);
  const factOf = (courseId: string) => facts[missing.indexOf(courseId)]?.data;

  const save = useMutation({
    mutationFn: () => (savedId === null ? createPlan(planIn(draft, true)) : updatePlan(savedId, planIn(draft, false))),
    onSuccess: (plan) => {
      setErrors([]);
      queryClient.setQueryData(planKey(plan.id), plan);
      void queryClient.invalidateQueries({ queryKey: PLANS_KEY, exact: true });
      if (savedId === null) {
        leave(`/planner/${plan.id}`); // no leave prompt after a save
        return;
      }
      const saved = draftFromPlan(plan);
      const next = { ...saved, terms: sortedTerms([...draft.terms, ...saved.terms]) };
      setDraft(next);
      setBaseline(next);
    },
    onError: (error) => setErrors(saveErrors(error)),
  });

  const remove = useMutation({
    mutationFn: () => deletePlan(savedId as number),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: planKey(savedId as number), exact: true });
      void queryClient.invalidateQueries({ queryKey: PLANS_KEY, exact: true });
      leave("/planner");
    },
    onError: (error) => {
      if (isHandledElsewhere(error)) {
        setConfirmDelete(false);
        return;
      }
      setDeleteError(saveErrors(error).join(" "));
    },
  });

  function discard() {
    setErrors([]);
    setNotice(null);
    if (savedId !== null) {
      setDraft(baseline);
      return;
    }
    const fresh = emptyDraft(defaultName("New plan", plans.data?.map((p) => p.name) ?? []));
    setDraft(fresh);
    setBaseline(fresh);
  }

  const update = (change: (d: PlanDraft) => PlanDraft) => setDraft((d) => change(d));
  const addEntry = (entry: DraftEntry) =>
    update((d) => ({ ...d, entries: [...d.entries, entry], terms: sortedTerms([...d.terms, entry.term]) }));
  const removeEntry = (entry: DraftEntry) =>
    update((d) => ({ ...d, entries: d.entries.filter((e) => e !== entry) }));
  const toggleProgram = (slug: string, on: boolean) =>
    update((d) => ({ ...d, programs: on ? [...d.programs, slug] : d.programs.filter((p) => p !== slug) }));

  const declaredSlugs = new Set(declared.map((p) => p.slug));
  const nameOf = (slug: string) => programs.data?.find((p) => p.slug === slug)?.name ?? slug;
  const addable = upcomingTerms(12).filter((t) => !draft.terms.includes(t));
  const started = new Set([
    ...(projection.data?.started_terms ?? []),
    ...draft.entries.filter((e) => e.started).map((e) => e.term),
  ]);
  const trimmedName = draft.name.trim();

  return (
    <main className="page planner-page" data-saved-id={savedId ?? "new"}>
      <ConfirmDialog
        open={blocker.state === "blocked"}
        title="Leave without saving?"
        text={LEAVE_PROMPT}
        confirmLabel="Leave"
        onConfirm={() => blocker.proceed?.()}
        onCancel={() => blocker.reset?.()}
        testId="leave-prompt"
      />
      <ConfirmDialog
        open={confirmDiscard}
        title="Discard your changes?"
        text={`Are you sure you want to discard the unsaved changes to ${draft.name}?`}
        confirmLabel="Discard changes"
        onConfirm={() => {
          setConfirmDiscard(false);
          discard();
        }}
        onCancel={() => setConfirmDiscard(false)}
        testId="discard-dialog"
      />
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this plan?"
        text={`Are you sure you want to delete ${draft.name}? This can't be undone.`}
        confirmLabel="Delete plan"
        pendingLabel="Deleting…"
        pending={remove.isPending}
        error={deleteError}
        onConfirm={() => {
          setDeleteError(null);
          remove.mutate();
        }}
        onCancel={() => setConfirmDelete(false)}
        testId="delete-confirm"
      />

      <h1>Planner</h1>

      <header className="page-head">
        <div>
          {/* Restyle → Planner name: a framed field with a pen, so it reads as editable. */}
          <label className="plan-name-field">
            <input
              className="plan-name"
              aria-label="Plan name"
              data-testid="plan-name"
              maxLength={60}
              value={draft.name}
              onChange={(event) => update((d) => ({ ...d, name: event.target.value }))}
            />
            <PenIcon />
          </label>
          {draft.fromAdvisorRunId !== null && (
            <p className="muted" data-testid="advisor-line">
              {ADVISOR_LINE}
            </p>
          )}
        </div>
        <div className="head-actions">
          <PlanSwitcher savedId={savedId} onGo={(to) => navigate(to)} />
          <button
            type="button"
            className="btn primary"
            data-testid="save-plan"
            disabled={!dirty || save.isPending || trimmedName === "" || trimmedName.length > 60}
            onClick={() => save.mutate()}
          >
            Save
          </button>
          <button type="button" className="btn danger" data-testid="discard-plan" onClick={() => setConfirmDiscard(true)}>
            Discard changes
          </button>
          {savedId !== null && (
            <button
              type="button"
              className="btn danger"
              data-testid="delete-plan"
              onClick={() => {
                setDeleteError(null);
                setConfirmDelete(true);
              }}
            >
              Delete plan
            </button>
          )}
        </div>
      </header>

      {errors.length > 0 && (
        <ul className="form-error" role="alert" data-testid="save-error">
          {errors.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
      {notice && (
        <p className="notice" data-testid="programs-notice">
          Only 3 extra programs fit in a plan; kept {notice.map(nameOf).join(", ")}.
        </p>
      )}

      <section className="card programs-panel" data-testid="programs-panel">
        <h2>Programs</h2>
        {declared.length > 0 && (
          <p className="muted" data-testid="declared-projected">
            Always projected (declared): {declared.map((p) => p.name).join(", ")}
          </p>
        )}
        <ul className="program-checks">
          {(programs.data ?? [])
            .filter((p) => !declaredSlugs.has(p.slug))
            .map((p) => {
              const checked = draft.programs.includes(p.slug);
              return (
                <li key={p.slug}>
                  <label className="inline">
                    <input
                      type="checkbox"
                      name="plan-program"
                      value={p.slug}
                      checked={checked}
                      disabled={!checked && draft.programs.length >= MAX_EXTRA_PROGRAMS}
                      onChange={(event) => toggleProgram(p.slug, event.target.checked)}
                    />{" "}
                    {p.name}
                  </label>
                </li>
              );
            })}
        </ul>
      </section>

      <ImpactPanel projection={projection} />

      <section className="card" data-testid="terms">
        <div className="terms-head">
          <h2>Terms</h2>
          <select
            name="add-term-column"
            data-testid="add-term"
            value=""
            disabled={draft.terms.length >= MAX_TERMS}
            onChange={(event) => update((d) => ({ ...d, terms: sortedTerms([...d.terms, event.target.value]) }))}
          >
            <option value="">+ Add term</option>
            {addable.map((t) => (
              <option key={t} value={t}>
                {formatTerm(t)}
              </option>
            ))}
          </select>
        </div>
        <div className="term-columns">
          {draft.terms.map((term) => {
            const entries = draft.entries.filter((e) => e.term === term);
            const credits = projection.data?.credits_by_term[term];
            return (
              <div key={term} className="term-column" data-term={term}>
                <h3>
                  {formatTerm(term)}{" "}
                  {credits !== undefined && (
                    <span className="muted small" data-testid="column-credits">
                      {formatCredits(credits)} credits
                    </span>
                  )}
                </h3>
                {started.has(term) && (
                  <p className="notice warn small" data-testid="started-notice">
                    {STARTED_NOTICE}
                  </p>
                )}
                <ul className="course-cards">
                  {entries.map((entry) => {
                    const fact = factOf(entry.course_id);
                    const prereq = projection.data?.prereqs.find(
                      (p) => p.course_id === entry.course_id && p.term === term,
                    )?.result;
                    return (
                      <li key={`${entry.course_id}-${term}`} className="course-card" data-course-id={entry.course_id}>
                        <div className="req-head">
                          <b data-testid="card-code">{entry.code ?? fact?.code ?? entry.course_id}</b>
                          <span className="muted">{formatCredits(entry.credits)} cr</span>
                        </div>
                        {(entry.title ?? fact?.title) && <p className="small">{entry.title ?? fact?.title}</p>}
                        {prereq && (
                          <p className="small muted" data-testid="card-prereq">
                            {prereqText(prereq.result, prereq.note)}
                          </p>
                        )}
                        <button type="button" className="btn small" onClick={() => removeEntry(entry)}>
                          Remove
                        </button>
                      </li>
                    );
                  })}
                </ul>
                {entries.length === 0 && (
                  <button
                    type="button"
                    className="btn small"
                    data-testid="remove-term"
                    onClick={() => update((d) => ({ ...d, terms: d.terms.filter((t) => t !== term) }))}
                  >
                    Remove term
                  </button>
                )}
              </div>
            );
          })}
        </div>
        {draft.terms.length === 0 && <p className="muted">No terms yet. Add one to start planning.</p>}
      </section>

      <AddCourse draft={draft} onAdd={addEntry} />
    </main>
  );
}
