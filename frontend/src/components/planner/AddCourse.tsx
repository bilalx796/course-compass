// *Add a course* (docs/spec.md → Frontend structure → Step 5): catalog search, then one would-count
// request with every shown result as a candidate in the chosen term. The API checks each candidate
// on its own: a result with a `problem` shows that text in place of *Add* (its `prereq` is null).
// The offering hint shows here only.

import { useState } from "react";
import { isHandledElsewhere } from "../../api/errors";
import type { CourseSearchResult, WouldCount } from "../../api/types";
import { offeringHint } from "../../lib/offering";
import { formatTerm } from "../../lib/terms";
import { formatCredits, messageOf } from "../record/queries";
import { MAX_COURSES_PER_TERM, type DraftEntry, type PlanDraft, projectBody } from "./draft";
import { prereqText } from "./labels";
import { useCatalogSearch, useWouldCount } from "./queries";

type WouldCountResult = WouldCount["results"][number];

function creditOptions(min: number, max: number): number[] {
  const out: number[] = [];
  for (let c = min; c <= max + 1e-9; c += 1) out.push(Math.round(c * 10) / 10);
  if (out[out.length - 1] !== max) out.push(max);
  return out;
}

function countsLine(result: WouldCountResult): string {
  return result.counts_toward.length > 0
    ? `Would count toward: ${result.counts_toward.map((c) => c.label).join("; ")}`
    : "Would count toward: nothing outstanding.";
}

function Result({
  hit,
  term,
  draft,
  result,
  countFailed,
  onAdd,
}: {
  hit: CourseSearchResult;
  term: string;
  draft: PlanDraft;
  /** This result's would-count answer; undefined until it arrives. */
  result: WouldCountResult | undefined;
  /** The would-count request failed: *Add* stays available, with the local limits only. */
  countFailed: boolean;
  onAdd: (entry: DraftEntry) => void;
}) {
  const options = creditOptions(hit.credits_min, hit.credits_max);
  const [credits, setCredits] = useState(hit.credits_min);
  const hint = offeringHint(hit.typically_offered, term, hit.code);
  const inTerm = draft.entries.filter((e) => e.term === term);
  // Without an answer the save rules can't be shown, so only the two obvious ones are applied.
  const locallyRefused =
    inTerm.some((e) => e.course_id === hit.course_id) || inTerm.length >= MAX_COURSES_PER_TERM;
  const canAdd = result ? result.problem === null : countFailed && !locallyRefused;

  return (
    <li className="add-result" data-course-id={hit.course_id}>
      <div className="req-head">
        <b>{hit.code}</b> <span>{hit.title}</span> <span className="muted">{hit.credits} cr</span>
      </div>
      {result && result.problem === null && (
        <>
          <p className="small" data-testid="would-count">{countsLine(result)}</p>
          {result.prereq && (
            <p className="small muted" data-testid="result-prereq">
              {prereqText(result.prereq.result, result.prereq.note)}
            </p>
          )}
        </>
      )}
      {hint && (
        <p className="small muted" data-testid="offering">
          {hint.text}
          {hint.warning && <span className="prereq-warning"> {hint.warning}</span>}
        </p>
      )}
      {result && result.problem !== null ? (
        <p className="small prereq-warning" data-testid="problem">
          {result.problem}
        </p>
      ) : (
        <div className="add-actions">
          {options.length > 1 && (
            <select
              aria-label={`Credits for ${hit.code}`}
              data-testid="credits-select"
              value={credits}
              onChange={(event) => setCredits(Number(event.target.value))}
            >
              {options.map((c) => (
                <option key={c} value={c}>
                  {formatCredits(c)} cr
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            className="btn small"
            disabled={!canAdd}
            onClick={() => onAdd({ course_id: hit.course_id, term, credits, code: hit.code, title: hit.title })}
          >
            Add
          </button>
        </div>
      )}
    </li>
  );
}

export function AddCourse({ draft, onAdd }: { draft: PlanDraft; onAdd: (entry: DraftEntry) => void }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const term = chosen !== null && draft.terms.includes(chosen) ? chosen : draft.terms[0] ?? null;
  const search = useCatalogSearch(q);
  const results = term && q.trim().length >= 2 ? search.data ?? [] : [];
  const base = projectBody(draft);
  const counts = useWouldCount(
    term && results.length > 0
      ? {
          programs: base?.programs ?? [],
          entries: base?.entries ?? [],
          candidates: results.map((hit) => ({ course_id: hit.course_id, term })),
        }
      : null,
  );
  const countFailed = counts.isError;

  return (
    <section className="card add-course" data-testid="add-course">
      <h2>Add a course</h2>
      {draft.terms.length === 0 ? (
        <p className="muted">Add a term first.</p>
      ) : (
        <>
          <label className="field inline-field">
            <span>Term</span>
            <select name="add-term" value={term ?? ""} onChange={(event) => setChosen(event.target.value)}>
              {draft.terms.map((t) => (
                <option key={t} value={t}>
                  {formatTerm(t)}
                </option>
              ))}
            </select>
          </label>
          <input
            id="plan-course-search"
            type="search"
            placeholder="Search by code or title"
            value={q}
            onChange={(event) => setQ(event.target.value)}
          />
          {search.isError && !isHandledElsewhere(search.error) && (
            <p className="form-error" role="alert">{messageOf(search.error)}</p>
          )}
          {countFailed && !isHandledElsewhere(counts.error) && (
            <p className="form-error" role="alert" data-testid="would-count-error">{messageOf(counts.error)}</p>
          )}
          {results.length > 0 && term && (
            <ul className="add-results">
              {results.map((hit) => (
                <Result
                  key={`${hit.course_id}-${term}`}
                  hit={hit}
                  term={term}
                  draft={draft}
                  result={counts.data?.results.find((x) => x.course_id === hit.course_id)}
                  countFailed={countFailed}
                  onAdd={onAdd}
                />
              ))}
            </ul>
          )}
          {term && q.trim().length >= 2 && search.data?.length === 0 && <p className="muted">No courses found.</p>}
        </>
      )}
    </section>
  );
}
