// The two pieces built from GET /api/programs: the picker and the header's switcher (docs/spec.md
// → Frontend structure → Step 3b). A failed list shows a local error with Retry in their place
// only; it never hides an audit that loaded.

import { Link, useNavigate } from "react-router-dom";
import { isHandledElsewhere } from "../../api/errors";
import { messageOf } from "../record/queries";
import { usePrograms } from "./queries";

export function auditPath(slug: string): string {
  return `/audit/${encodeURIComponent(slug)}`;
}

function ListError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  if (isHandledElsewhere(error)) return null; // stale, or user_mismatch (the account notice)
  return (
    <div className="local-error" role="alert" data-testid="programs-error">
      <span className="form-error">{messageOf(error)}</span>{" "}
      <button type="button" className="btn" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}

export function ProgramPicker() {
  const programs = usePrograms();
  return (
    <section className="card picker" data-testid="program-picker">
      <h2>Choose a program to audit</h2>
      {programs.isPending && <p className="muted">Loading…</p>}
      {programs.isError && (
        <ListError error={programs.error} onRetry={() => void programs.refetch()} />
      )}
      {programs.data && (
        <ul className="picker-list">
          {programs.data.map((program) => (
            <li key={program.slug}>
              <Link to={auditPath(program.slug)} data-slug={program.slug}>
                {program.name}
              </Link>{" "}
              <span className="muted">
                · {program.type} · Catalog year {program.catalog_year}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/**
 * *Source ↗*: the current program's Guide page from the program list, in a new tab. Nothing while
 * the list loads or after it failed (the switcher shows that error), or for a non-https URL.
 */
export function SourceLink({ slug }: { slug: string }) {
  const programs = usePrograms();
  const url = programs.data?.find((program) => program.slug === slug)?.source_url;
  if (!url || !url.startsWith("https://")) return null;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" data-testid="source-link">
      Source ↗
    </a>
  );
}

export function ProgramSwitcher({ current }: { current: string }) {
  const programs = usePrograms();
  const navigate = useNavigate();
  if (programs.isError) {
    return <ListError error={programs.error} onRetry={() => void programs.refetch()} />;
  }
  return (
    <label className="switcher">
      <span className="visually-hidden">Program</span>
      <select
        name="program"
        data-testid="program-switcher"
        value={current}
        disabled={!programs.data}
        onChange={(event) => navigate(auditPath(event.target.value))}
      >
        {/* The current program, even before the list loads. */}
        {!programs.data?.some((p) => p.slug === current) && <option value={current}>{current}</option>}
        {programs.data?.map((program) => (
          <option key={program.slug} value={program.slug}>
            {program.name}
          </option>
        ))}
      </select>
    </label>
  );
}
