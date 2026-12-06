// Screen 3, Degree audit (docs/spec.md → Screens → What each screen shows; Frontend structure →
// Step 3b). It renders ProgramAudit as sent: no status, count or text of its own.

import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { isApiError } from "../api/errors";
import type { NodeResult, ProgramAudit } from "../api/types";
import { IneligibleNotice, SummaryLines } from "../components/audit/AuditSummary";
import {
  auditPath,
  ProgramPicker,
  ProgramSwitcher,
  SourceLink,
} from "../components/audit/ProgramChoice";
import { useAudit, useDeclaredSlug } from "../components/audit/queries";
import { AdvisorIcon } from "../components/Icons";
import { RequirementTree } from "../components/audit/RequirementTree";
import { StatusBadge, StatusLegend } from "../components/audit/StatusBadge";
import { ErrorState, Loading } from "../components/PageState";
import { advisorQuestion, type AdvisorHandoff, type PlannerHandoff } from "../lib/handoff";

export function AuditPage() {
  const { slug } = useParams();
  return slug === undefined ? <BareAudit /> : <Audit key={slug} slug={slug} />;
}

/**
 * Bare /audit: the first declared program with a published slug, replacing this history entry so
 * *Back* doesn't bounce; else the picker. A failed program-names request is an error with Retry,
 * never an empty result.
 */
function BareAudit() {
  const { slug, me, names } = useDeclaredSlug();
  if (me.isPending || names.isPending) return <Loading />;
  if (!names.data) return <ErrorState error={names.error} onRetry={() => void names.refetch()} />;
  if (slug === undefined) return <Loading />; // no user: the guard handles a signed-out user
  if (slug !== null) return <Navigate to={auditPath(slug)} replace />;

  return (
    <main className="page audit-page">
      <header className="page-head">
        <h1>Degree Audit</h1>
      </header>
      <ProgramPicker />
    </main>
  );
}

function Audit({ slug }: { slug: string }) {
  const audit = useAudit(slug);
  if (audit.isPending) return <Loading />;
  if (!audit.data) {
    if (isApiError(audit.error) && audit.error.status === 404) {
      return (
        <main className="page audit-page">
          <header className="page-head">
            <h1>Degree Audit</h1>
          </header>
          <p className="notice" role="alert" data-testid="audit-not-found">
            This program isn't available.
          </p>
          <ProgramPicker />
        </main>
      );
    }
    return <ErrorState error={audit.error} onRetry={() => void audit.refetch()} />;
  }
  return <AuditView slug={slug} audit={audit.data} />;
}

function AuditView({ slug, audit }: { slug: string; audit: ProgramAudit }) {
  const navigate = useNavigate();

  const askAdvisor = (node: NodeResult) =>
    node.parent === null && node.status !== "satisfied" ? (
      <button
        type="button"
        className="btn icon-btn"
        data-testid="ask-advisor"
        aria-label={`Ask the advisor about ${node.label}`}
        data-tip="Ask the advisor"
        onClick={() =>
          navigate("/advisor", {
            state: { question: advisorQuestion(node.label, audit.name) } satisfies AdvisorHandoff,
          })
        }
      >
        <AdvisorIcon />
      </button>
    ) : null;

  return (
    <main className="page audit-page" data-slug={slug}>
      <header className="page-head">
        <div>
          <h1>Degree Audit</h1>
          <h2 className="program-name" data-testid="audit-name">{audit.name}</h2>
          <p className="muted">
            <span data-testid="audit-catalog-year">Catalog year {audit.catalog_year}</span>{" "}
            <SourceLink slug={slug} />
          </p>
        </div>
        <div className="head-actions">
          <ProgramSwitcher current={slug} />
          <Link
            className="btn"
            to="/planner"
            state={{ programs: [slug] } satisfies PlannerHandoff}
            data-testid="open-planner"
          >
            Open planner
          </Link>
          <Link className="btn" to="/discover">
            See nearby programs →
          </Link>
        </div>
      </header>

      <IneligibleNotice audit={audit} />

      <section className="card audit-summary" data-testid="audit-summary">
        <SummaryLines audit={audit} />
      </section>

      <section className="card">
        <h2>Requirements</h2>
        <StatusLegend />
        <RequirementTree nodes={audit.requirements} action={askAdvisor} testId="requirements" collapsible />
      </section>

      {audit.constraints.length > 0 && (
        <section className="card">
          <h2>Constraints</h2>
          <ul className="req-tree" data-testid="constraints">
            {audit.constraints.map((constraint) => (
              <li key={constraint.id} className="req-row req-top" data-constraint-id={constraint.id}>
                <div className="req-head">
                  <span className="req-label">{constraint.label}</span>
                  <span className="req-end">
                    <StatusBadge status={constraint.status} />
                  </span>
                </div>
                <p className="muted">{constraint.detail}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {audit.notes.length > 0 && (
        <section className="card">
          <h2>Notes</h2>
          <ul className="req-tree" data-testid="notes">
            {audit.notes.map((note) => (
              <li key={note.id} className="req-row req-top" data-note-id={note.id}>
                <div className="req-head">
                  <span className="req-label">{note.text}</span>
                  <span className="req-end">
                    <StatusBadge status={note.status} />
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {audit.to_declare.length > 0 && (
        <section className="card" data-testid="to-declare">
          <h2>
            To declare this program{" "}
            {audit.to_declare_status && <StatusBadge status={audit.to_declare_status} />}
          </h2>
          <RequirementTree nodes={audit.to_declare} testId="to-declare-tree" collapsible />
        </section>
      )}
    </main>
  );
}
