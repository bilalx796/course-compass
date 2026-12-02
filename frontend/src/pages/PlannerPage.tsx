// Screen 6, Planner (docs/spec.md → Screens → What each screen shows; Frontend structure → Step 5).
// /planner is a new, unsaved plan (from a hand-off when there is one); /planner/:id a saved one.

import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useParams } from "react-router-dom";
import { getProgramNames } from "../api/auth";
import { isApiError } from "../api/errors";
import { useMe } from "../auth/useMe";
import { ErrorState, Loading } from "../components/PageState";
import { draftFromHandoff, draftFromPlan } from "../components/planner/draft";
import { PlanEditor, type DeclaredProgram } from "../components/planner/PlanEditor";
import { usePlan, usePlans } from "../components/planner/queries";
import { PROGRAM_NAMES_KEY } from "../components/record/queries";
import { readPlannerHandoff } from "../lib/handoff";

export function PlannerPage() {
  const { id } = useParams();
  if (id === undefined) return <NewPlan />;
  const planId = Number(id);
  return Number.isInteger(planId) && planId > 0 ? <SavedPlan key={planId} id={planId} /> : <NotAvailable />;
}

/** The student's declared programs that have a published document: always projected. */
function useDeclared() {
  const me = useMe();
  const names = useQuery({ queryKey: PROGRAM_NAMES_KEY, queryFn: getProgramNames, staleTime: Infinity });
  const declared: DeclaredProgram[] = [];
  if (me.data && names.data) {
    for (const name of me.data.declared_programs) {
      const slug = names.data.find((entry) => entry.name === name)?.slug;
      if (slug) declared.push({ slug, name });
    }
  }
  return { names, ready: !!me.data && !!names.data, declared };
}

function NotAvailable() {
  return (
    <main className="page planner-page">
      <p className="notice" role="alert" data-testid="plan-not-found">
        This plan isn't available.
      </p>
      <Link className="btn" to="/planner">
        New plan
      </Link>
    </main>
  );
}

function NewPlan() {
  const location = useLocation();
  const { names, ready, declared } = useDeclared();
  // Taken names, for the default name: wait for a fresh list (the cached one may predate a save).
  // A failure only skips the suffix. Later refetches don't reach the editor's starting state.
  const plans = usePlans();
  if (names.isError) return <ErrorState error={names.error} onRetry={() => void names.refetch()} />;
  if (!ready || !(plans.isFetchedAfterMount || plans.isError)) return <Loading />;
  const { draft, kept } = draftFromHandoff(
    readPlannerHandoff(location.state),
    new Set(declared.map((p) => p.slug)),
    plans.data?.map((p) => p.name) ?? [],
  );
  return <PlanEditor key="new" initial={draft} savedId={null} declared={declared} kept={kept} />;
}

function SavedPlan({ id }: { id: number }) {
  const plan = usePlan(id);
  const { names, ready, declared } = useDeclared();
  if (plan.isPending || (!ready && !names.isError)) return <Loading />;
  if (!plan.data) {
    if (isApiError(plan.error) && plan.error.status === 404) return <NotAvailable />;
    return <ErrorState error={plan.error} onRetry={() => void plan.refetch()} />;
  }
  if (names.isError) return <ErrorState error={names.error} onRetry={() => void names.refetch()} />;
  return <PlanEditor key={id} initial={draftFromPlan(plan.data)} savedId={id} declared={declared} kept={null} />;
}
