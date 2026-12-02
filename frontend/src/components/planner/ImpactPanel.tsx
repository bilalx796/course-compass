// Projected impact: per projected program, the current path beside this plan (docs/spec.md →
// Frontend structure → Step 5). Both sides are engine output as sent.

import type { UseQueryResult } from "@tanstack/react-query";
import { isApiError, isHandledElsewhere } from "../../api/errors";
import type { ProgramAudit, Projection } from "../../api/types";
import { StatusBadge } from "../audit/StatusBadge";
import { messageOf } from "../record/queries";
import { useCurrentAudits } from "./queries";
import { remainingText, xOfYText } from "./labels";

function Summary({ audit, testId }: { audit: ProgramAudit | undefined; testId: string }) {
  if (!audit) return <p className="muted" data-testid={testId}>—</p>;
  return (
    <div data-testid={testId}>
      <p>{xOfYText(audit.x_of_y.x, audit.x_of_y.y)}</p>
      <p className="muted">{remainingText(audit.courses_remaining)}</p>
      <StatusBadge status={audit.status} />
    </div>
  );
}

/** The projection's error messages: each `fields` message, else the message. */
export function projectionErrors(error: unknown): string[] {
  if (isHandledElsewhere(error)) return [];
  if (isApiError(error) && error.fields && Object.keys(error.fields).length > 0) return Object.values(error.fields);
  return [messageOf(error)];
}

export function ImpactPanel({ projection }: { projection: UseQueryResult<Projection> }) {
  const audits = projection.data?.audits ?? [];
  const current = useCurrentAudits(audits.map((a) => a.slug));
  const updating = projection.isPlaceholderData || projection.isFetching;
  const errors = projection.isError ? projectionErrors(projection.error) : [];

  return (
    <section className="card impact" data-testid="impact" aria-busy={updating}>
      <h2>
        Projected impact {updating && projection.data && <span className="muted small" data-testid="updating">Updating…</span>}
      </h2>
      {errors.length > 0 && (
        <ul className="form-error" role="alert" data-testid="projection-error">
          {errors.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
      {!projection.data && !projection.isError && (
        <p className="muted">Add a course or a program to see the projection.</p>
      )}
      <div className={projection.isPlaceholderData ? "impact-rows dimmed" : "impact-rows"}>
        {audits.map((audit, index) => (
          <div key={audit.slug} className="impact-row" data-slug={audit.slug}>
            <h3>{audit.name}</h3>
            <div className="impact-sides">
              <div>
                <p className="impact-label">Current path</p>
                <Summary audit={current[index]?.data} testId="current-path" />
              </div>
              <div>
                <p className="impact-label">This plan (projected)</p>
                <Summary audit={audit} testId="this-plan" />
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
