// Screen 4, Explore programs (docs/spec.md → Screens → What each screen shows; Frontend structure →
// Step 6). It renders GET /api/discovery as sent: which programs appear, their order and every
// number are the engine's.

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { getDiscovery } from "../api/programs";
import type { ProgramAudit } from "../api/types";
import { FLAG_LINES } from "../components/audit/flags";
import { auditPath } from "../components/audit/ProgramChoice";
import { usePrograms } from "../components/audit/queries";
import { StatusBadge } from "../components/audit/StatusBadge";
import { ErrorState, Loading } from "../components/PageState";
import type { AdvisorHandoff, PlannerHandoff } from "../lib/handoff";
import { formatTerm } from "../lib/terms";

export const DISCOVERY_KEY = ["discovery"] as const;

function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Every assigned course across the requirements, once per course and term, in the order met. */
function coursesThatCount(audit: ProgramAudit) {
  const seen = new Set<string>();
  const out: { key: string; code: string; term: string; state: string }[] = [];
  for (const node of audit.requirements) {
    for (const course of node.assigned) {
      const key = `${course.course_id}|${course.term}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ key, code: course.code, term: course.term, state: course.state });
    }
  }
  return out;
}

function Card({ audit, type }: { audit: ProgramAudit; type: string | null }) {
  const { x, y } = audit.x_of_y;
  const remaining = audit.courses_remaining;
  const counts = coursesThatCount(audit);
  const missing = audit.requirements.filter(
    (node) => node.parent === null && node.status !== "satisfied" && node.status !== "in_progress",
  );
  return (
    <article className="card discover-card" data-slug={audit.slug}>
      <p className="muted small card-meta">
        {type && <span data-testid="card-type">{capitalized(type)} · </span>}
        <span data-testid="card-year">Catalog year {audit.catalog_year}</span>
      </p>
      <h2 data-testid="card-name">{audit.name}</h2>
      <p data-testid="card-summary">
        <b>
          {x} of {y} requirements satisfied or in progress
        </b>{" "}
        — About {remaining} {remaining === 1 ? "course" : "courses"} remaining
      </p>

      {counts.length > 0 && (
        <div className="card-block">
          <h3>Already counts</h3>
          <ul className="req-courses" data-testid="card-counts">
            {counts.map((course) => (
              <li key={course.key} data-state={course.state}>
                {course.state === "completed" ? "✓" : "◔"} {course.code} · {formatTerm(course.term)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {missing.length > 0 && (
        <div className="card-block">
          <h3>Still missing</h3>
          <ul className="req-tree" data-testid="card-missing">
            {missing.map((node) => (
              <li key={node.id} className="req-head" data-node-id={node.id}>
                <span className="req-label">{node.label}</span> <StatusBadge status={node.status} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {audit.to_declare_status && (
        <p data-testid="card-to-declare">
          To declare: <StatusBadge status={audit.to_declare_status} />
        </p>
      )}

      {audit.flags.length > 0 && (
        <ul className="flag-lines" data-testid="card-flags">
          {audit.flags.map((flag) => (
            <li key={flag} data-flag={flag}>
              {FLAG_LINES[flag]}
            </li>
          ))}
        </ul>
      )}

      {(audit.constraints.length > 0 || audit.notes.length > 0) && (
        <ul className="compact-list" data-testid="card-rules">
          {audit.constraints.map((constraint) => (
            <li key={`c-${constraint.id}`} data-constraint-id={constraint.id}>
              {constraint.label} <StatusBadge status={constraint.status} />
            </li>
          ))}
          {audit.notes.map((note) => (
            <li key={`n-${note.id}`} data-note-id={note.id}>
              {note.text} <StatusBadge status={note.status} />
            </li>
          ))}
        </ul>
      )}

      <div className="card-actions">
        <Link className="btn" to={auditPath(audit.slug)} data-testid="see-audit">
          See full audit
        </Link>
        <Link
          className="btn"
          to="/advisor"
          state={{ question: `Why is ${audit.name} a match?` } satisfies AdvisorHandoff}
          data-testid="card-ask"
        >
          Ask the advisor
        </Link>
        <Link
          className="btn"
          to="/planner"
          state={{ programs: [audit.slug] } satisfies PlannerHandoff}
          data-testid="card-what-if"
        >
          Add to what-if
        </Link>
      </div>
    </article>
  );
}

export function DiscoverPage() {
  const discovery = useQuery({ queryKey: DISCOVERY_KEY, queryFn: getDiscovery });
  const programs = usePrograms(); // types only; a failure leaves them out
  if (discovery.isPending) return <Loading />;
  if (!discovery.data) return <ErrorState error={discovery.error} onRetry={() => void discovery.refetch()} />;

  const { cards, hidden } = discovery.data;
  const typeOf = (slug: string) => programs.data?.find((p) => p.slug === slug)?.type ?? null;
  return (
    <main className="page discover-page">
      <header className="page-head">
        <div>
          <h1>Explore Programs</h1>
          <p className="muted" data-testid="discover-intro">
            Programs where at least 60% of requirements are satisfied or in progress. Your declared
            programs are on the Degree audit page.
          </p>
        </div>
      </header>

      {cards.length === 0 ? (
        <p className="notice" data-testid="no-cards">
          No programs reach 60% of their requirements yet.
        </p>
      ) : (
        <div className="discover-cards" data-testid="cards">
          {cards.map((audit) => (
            <Card key={audit.slug} audit={audit} type={typeOf(audit.slug)} />
          ))}
        </div>
      )}

      {hidden.length > 0 && (
        <details className="card hidden-programs" data-testid="hidden">
          <summary>
            {hidden.length} {hidden.length === 1 ? "program" : "programs"} hidden because you are not
            eligible to declare them
          </summary>
          <ul>
            {hidden.map((entry) => (
              <li key={entry.name} data-testid="hidden-line">
                {entry.name} — {entry.because.join(", ")}
              </li>
            ))}
          </ul>
        </details>
      )}
    </main>
  );
}
