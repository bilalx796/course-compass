// The review page's read-only parts (docs/spec.md → Frontend structure → Step 7b → Layout): the
// checks, the test audit, the highlighted source and the import details. Everything is shown as
// the API sent it; model output and Guide text are text nodes, never HTML.

import { Fragment } from "react";
import { Link } from "react-router-dom";
import type {
  DemoAudit,
  Highlights,
  ImportRow,
  OverlapWarning,
  RuleError,
  TestAudit,
  TestRun,
  UnsureItem,
} from "../../api/types";
import { StatusBadge } from "../audit/StatusBadge";
import { FLAG_NOTE, segments } from "./highlight";

export function Checks({
  errors,
  unsure,
  warnings,
  ticked,
  onTick,
  canTick,
}: {
  errors: RuleError[];
  unsure: UnsureItem[];
  warnings: OverlapWarning[];
  ticked: Set<string>;
  onTick: (key: string, on: boolean) => void;
  canTick: boolean;
}) {
  return (
    <section className="card review-checks" data-testid="checks">
      <h2>Validation errors</h2>
      {errors.length === 0 ? (
        <p data-testid="no-errors">No validation errors.</p>
      ) : (
        <ul className="review-list" data-testid="errors">
          {errors.map((e, i) => (
            <li key={i} className="review-error">
              {[e.check, e.where, e.message].filter((part) => part !== "").join(" · ")}
            </li>
          ))}
        </ul>
      )}
      {unsure.length > 0 && (
        <>
          <h2>Unsure</h2>
          <ul className="review-list" data-testid="unsure">
            {unsure.map((u, i) => (
              <li key={i}>{[u.id, u.where, u.reason ?? ""].filter((part) => part !== "").join(" · ")}</li>
            ))}
          </ul>
        </>
      )}
      {warnings.length > 0 && (
        <>
          <h2>Instruction-overlap warnings</h2>
          <ul className="review-list" data-testid="warnings">
            {warnings.map((w) => (
              <li key={w.key}>
                <label>
                  {canTick && (
                    <input
                      type="checkbox"
                      checked={ticked.has(w.key)}
                      onChange={(event) => onTick(w.key, event.target.checked)}
                      data-key={w.key}
                    />
                  )}{" "}
                  <b>{w.node_id}</b> · {w.message}
                </label>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function Run({ run }: { run: TestRun }) {
  if (run.error !== undefined && run.error !== null) return <span className="form-error">{run.error}</span>;
  return (
    <>
      {run.status && <StatusBadge status={run.status} />}{" "}
      {run.x_of_y && `${run.x_of_y.x} of ${run.x_of_y.y}`}
    </>
  );
}

export function TestAuditView({ testAudit, demo }: { testAudit: TestAudit; demo: DemoAudit[] }) {
  return (
    <section className="card" data-testid="test-audit">
      <h2>Test audit</h2>
      <p className="muted small">Display only; it never blocks approval.</p>
      <ul className="review-list">
        <li data-testid="empty-record">
          Empty record: <Run run={testAudit.empty_record} />
        </li>
        <li data-testid="every-named">
          Every named course: <Run run={testAudit.every_named_course} />
        </li>
      </ul>
      {demo.length > 0 && (
        <table className="review-demo" data-testid="demo-audits">
          <thead>
            <tr>
              <th>Demo student</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {demo.map((d) => (
              <tr key={d.username}>
                <td>{d.username}</td>
                <td>
                  <Run run={{ status: d.status ?? undefined, x_of_y: (d.x_of_y as TestRun["x_of_y"]) ?? undefined, error: d.error ?? undefined }} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export function SourceView({ highlights }: { highlights: Highlights }) {
  return (
    <div className="review-source" data-testid="source">
      {segments(highlights).map((s, i) => {
        const classes = [s.quotedBy.length > 0 ? "quoted" : "", s.flagged ? "flagged" : ""].filter(Boolean).join(" ");
        return (
          <Fragment key={i}>
            {s.labels.length > 0 && <span className="quote-label">{s.labels.join(", ")}</span>}
            {classes ? (
              <mark className={classes} data-quoted-by={s.quotedBy.join(" ")}>
                {s.text}
              </mark>
            ) : (
              s.text
            )}
            {s.flagEnds && <span className="flag-note"> {FLAG_NOTE} </span>}
          </Fragment>
        );
      })}
    </div>
  );
}

export function ImportDetails({ row }: { row: ImportRow }) {
  const tokens = [row.input_tokens, row.output_tokens].map((n) => (n === null ? "–" : String(n))).join(" in / ");
  return (
    <details className="card" data-testid="import-details">
      <summary>
        Import details (<Link to={`/admin/imports/${row.id}`}>import #{row.id}</Link>)
      </summary>
      <p className="small">
        Model {row.model_id} · prompt {row.prompt_version} · tokens {tokens} out ·{" "}
        {row.latency_ms === null ? "–" : `${(row.latency_ms / 1000).toFixed(1)} s`}
      </p>
      {(row.raw_outputs ?? []).map((output, i) => (
        <details key={i} data-testid="raw-output">
          <summary>Raw output, call {i + 1}</summary>
          <pre className="review-pre">{typeof output === "string" ? output : JSON.stringify(output, null, 2)}</pre>
        </details>
      ))}
    </details>
  );
}
