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

export const DISCOVERY_KEY = ["discovery"] as const;

function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** At most this many still-missing rows on a card (Restyle check 14); the rest is "and N more". */
const MISSING_SHOWN = 3;

function Card({ audit, type }: { audit: ProgramAudit; type: string | null }) {
  const { x, y } = audit.x_of_y;
  const remaining = audit.courses_remaining;
  const missing = audit.requirements.filter(
    (node) => node.parent === null && node.status !== "satisfied" && node.status !== "in_progress",
  );
  const more = missing.length - MISSING_SHOWN;
  // The DARS line is on every program; the audit page shows it (Step 6).
  const flags = audit.flags.filter((flag) => flag !== "degree_requirements_not_checked");
  return (
    <article className="card discover-card" data-slug={audit.slug}>
      <p className="muted small card-meta">
        {type && <span data-testid="card-type">{capitalized(type)} · </span>}
        <span data-testid="card-year">Catalog year {audit.catalog_year}</span>
      </p>
      <h2 data-testid="card-name">{audit.name}</h2>
      <p className="card-summary" data-testid="card-summary">
        <b>
          {x} of {y} requirements satisfied or in progress
        </b>
      </p>
      {y > 0 && (
        <div className="progress" aria-hidden="true" data-testid="card-progress">
          <span style={{ width: `${Math.min(100, (x / y) * 100)}%` }} />
        </div>
      )}
      <p className="muted" data-testid="card-remaining">
        About {remaining} {remaining === 1 ? "course" : "courses"} remaining
      </p>

      {missing.length > 0 && (
        <div className="card-block">
          <h3>Still missing</h3>
          <ul className="card-missing" data-testid="card-missing">
            {missing.slice(0, MISSING_SHOWN).map((node) => (
              <li key={node.id} data-node-id={node.id}>
                <span className="req-label">{node.label}</span>
                <StatusBadge status={node.status} />
              </li>
            ))}
          </ul>
          {more > 0 && (
            <p className="muted small" data-testid="card-more">
              and {more} more
            </p>
          )}
        </div>
      )}

      {audit.to_declare_status && (
        <p className="card-to-declare" data-testid="card-to-declare">
          To declare: <StatusBadge status={audit.to_declare_status} />
        </p>
      )}

      {flags.length > 0 && (
        <ul className="flag-lines" data-testid="card-flags">
          {flags.map((flag) => (
            <li key={flag} data-flag={flag}>
              {FLAG_LINES[flag]}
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
                {entry.name} ({entry.because.join(", ")})
              </li>
            ))}
          </ul>
        </details>
      )}
    </main>
  );
}
