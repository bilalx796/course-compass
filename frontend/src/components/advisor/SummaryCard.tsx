// *Where you stand now*: the student's audit summary, shown when the advisor has no answer
// (docs/spec.md → Frontend structure → Step 4 → The summary card). Every value is the engine's, as
// sent. Mounted only when it is due, so nothing is requested before that. While loading, or when a
// request failed with nothing cached, it shows nothing: the advisor's message stands alone.

import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { PlannerHandoff } from "../../lib/handoff";
import { IneligibleNotice, SummaryLines } from "../audit/AuditSummary";
import { auditPath } from "../audit/ProgramChoice";
import { useAudit, useDeclaredSlug } from "../audit/queries";
import { StatusBadge } from "../audit/StatusBadge";

export function SummaryCard() {
  const { slug } = useDeclaredSlug();
  if (slug === undefined) return null; // loading, or the program names failed
  if (slug === null) {
    return (
      <Card slug={null}>
        <p>None of your declared programs can be audited here yet.</p>
      </Card>
    );
  }
  return <ProgramSummary slug={slug} />;
}

function ProgramSummary({ slug }: { slug: string }) {
  const audit = useAudit(slug).data;
  if (!audit) return null;
  const unfinished = [
    ...audit.requirements.filter((node) => node.parent === null),
    ...audit.constraints,
  ].filter((line) => line.status !== "satisfied");

  return (
    <Card slug={slug}>
      <p className="muted">From the audit engine, not the advisor. This may not answer your question.</p>
      <p>
        <b data-testid="summary-name">{audit.name}</b> <StatusBadge status={audit.status} />{" "}
        <span className="muted">Catalog year {audit.catalog_year}</span>
      </p>
      <IneligibleNotice audit={audit} />
      <SummaryLines audit={audit} />
      {unfinished.length > 0 && (
        <>
          <h3>Not finished yet</h3>
          <ul className="req-tree" data-testid="unfinished">
            {unfinished.map((line) => (
              <li key={line.id} className="req-row" data-line-id={line.id}>
                <div className="req-head">
                  <span className="req-label">{line.label}</span>
                  <StatusBadge status={line.status} />
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

function Card({ slug, children }: { slug: string | null; children: ReactNode }) {
  return (
    <section className="card" data-testid="summary-card" data-slug={slug ?? ""}>
      <h2>Where you stand now</h2>
      {children}
      <div className="card-actions">
        <Link className="btn" to={slug === null ? "/audit" : auditPath(slug)}>
          Full audit
        </Link>
        <Link
          className="btn"
          to="/planner"
          state={slug === null ? undefined : ({ programs: [slug] } satisfies PlannerHandoff)}
        >
          Planner
        </Link>
        <Link className="btn" to="/discover">
          Nearby programs
        </Link>
      </div>
    </section>
  );
}
