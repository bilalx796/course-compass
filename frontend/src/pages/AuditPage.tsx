// Screen 3, Degree audit (docs/spec.md → Screens → What each screen shows; Frontend structure →
// Step 3b). It renders ProgramAudit as sent: no status, count or text of its own.

import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { getProgramNames } from "../api/auth";
import { isApiError } from "../api/errors";
import type { AuditFlag, NodeResult, ProgramAudit } from "../api/types";
import { useMe } from "../auth/useMe";
import { auditPath, ProgramPicker, ProgramSwitcher } from "../components/audit/ProgramChoice";
import { useAudit } from "../components/audit/queries";
import { RequirementTree } from "../components/audit/RequirementTree";
import { StatusBadge, StatusLegend } from "../components/audit/StatusBadge";
import { ErrorState, Loading } from "../components/PageState";
import { PROGRAM_NAMES_KEY } from "../components/record/queries";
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
  const me = useMe();
  const names = useQuery({
    queryKey: PROGRAM_NAMES_KEY,
    queryFn: getProgramNames,
    staleTime: Infinity, // as on My record
  });
  if (me.isPending || names.isPending) return <Loading />;
  if (!names.data) return <ErrorState error={names.error} onRetry={() => void names.refetch()} />;
  if (!me.data) return <Loading />; // the guard handles a signed-out user

  const slugByName = new Map(names.data.map((entry) => [entry.name, entry.slug]));
  const slug = me.data.declared_programs
    .map((name) => slugByName.get(name) ?? null)
    .find((candidate): candidate is string => candidate !== null);
  if (slug !== undefined) return <Navigate to={auditPath(slug)} replace />;

  return (
    <main className="page audit-page">
      <header className="page-head">
        <h1>Degree audit</h1>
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
            <h1>Degree audit</h1>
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

const FLAG_LINES: Record<AuditFlag, string> = {
  needs_review: "Some lines need review.",
  degree_requirements_not_checked:
    "University and L&S degree requirements are not checked by Course Compass; see DARS.",
  // Program rules → Double counting and sharing.
  sharing_disclaimer:
    "Assumes courses can also count toward your major; this certificate's Guide page sets no limit. Confirm with an advisor.",
};

function AuditView({ slug, audit }: { slug: string; audit: ProgramAudit }) {
  const navigate = useNavigate();
  const { x, y } = audit.x_of_y;
  const remaining = audit.courses_remaining;

  const askAdvisor = (node: NodeResult) =>
    node.parent === null && node.status !== "satisfied" ? (
      <button
        type="button"
        className="btn small"
        data-testid="ask-advisor"
        onClick={() =>
          navigate("/advisor", {
            state: { question: advisorQuestion(node.label, audit.name) } satisfies AdvisorHandoff,
          })
        }
      >
        Ask the advisor
      </button>
    ) : null;

  return (
    <main className="page audit-page" data-slug={slug}>
      <header className="page-head">
        <div>
          <h1 data-testid="audit-name">{audit.name}</h1>
          {/* The Guide source link waits for source_url in GET /api/programs (pending Bilal). */}
          <p className="muted" data-testid="audit-catalog-year">
            Catalog year {audit.catalog_year}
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

      {!audit.eligible && (
        <p className="notice warn" role="status" data-testid="ineligible">
          Not available with your declared program: {audit.ineligible_because.join(", ")}.
        </p>
      )}

      <section className="card audit-summary" data-testid="audit-summary">
        <p className="summary-line">
          <b data-testid="x-of-y">
            {x} of {y} requirements satisfied or in progress
          </b>
        </p>
        <p data-testid="courses-remaining">
          About {remaining} {remaining === 1 ? "course" : "courses"} remaining
        </p>
        {audit.flags.length > 0 && (
          <ul className="flag-lines">
            {audit.flags.map((flag) => (
              <li key={flag} data-flag={flag}>
                {FLAG_LINES[flag]}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <h2>Requirements</h2>
        <StatusLegend />
        <RequirementTree nodes={audit.requirements} action={askAdvisor} testId="requirements" />
      </section>

      {audit.constraints.length > 0 && (
        <section className="card">
          <h2>Constraints</h2>
          <ul className="req-tree" data-testid="constraints">
            {audit.constraints.map((constraint) => (
              <li key={constraint.id} className="req-row" data-constraint-id={constraint.id}>
                <div className="req-head">
                  <span className="req-label">{constraint.label}</span>
                  <StatusBadge status={constraint.status} />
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
              <li key={note.id} className="req-row" data-note-id={note.id}>
                <div className="req-head">
                  <span className="req-label">{note.text}</span>
                  <StatusBadge status={note.status} />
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
          <RequirementTree nodes={audit.to_declare} testId="to-declare-tree" />
        </section>
      )}
    </main>
  );
}
