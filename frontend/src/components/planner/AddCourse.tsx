// *Add a course* (docs/spec.md → Frontend structure → Step 5): catalog search, then one would-count
// request for the shown results in the chosen term. The offering hint shows here only.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { getRecord } from "../../api/record";
import { isHandledElsewhere } from "../../api/errors";
import type { CourseSearchResult } from "../../api/types";
import { offeringHint } from "../../lib/offering";
import { formatTerm } from "../../lib/terms";
import { formatCredits, messageOf, RECORD_KEY } from "../record/queries";
import { MAX_COURSES_PER_TERM, type DraftEntry, type PlanDraft, projectBody } from "./draft";
import { prereqText } from "./labels";
import { useCatalogSearch, useWouldCount } from "./queries";

function creditOptions(min: number, max: number): number[] {
  const out: number[] = [];
  for (let c = min; c <= max + 1e-9; c += 1) out.push(Math.round(c * 10) / 10);
  if (out[out.length - 1] !== max) out.push(max);
  return out;
}

function Result({
  hit,
  term,
  draft,
  countsLine,
  prereqLine,
  onRecord,
  onAdd,
}: {
  hit: CourseSearchResult;
  term: string;
  draft: PlanDraft;
  countsLine: string | null;
  prereqLine: string | null;
  onRecord: boolean;
  onAdd: (entry: DraftEntry) => void;
}) {
  const options = creditOptions(hit.credits_min, hit.credits_max);
  const [credits, setCredits] = useState(hit.credits_min);
  const inTerm = draft.entries.filter((e) => e.term === term);
  const already = inTerm.some((e) => e.course_id === hit.course_id);
  const full = inTerm.length >= MAX_COURSES_PER_TERM;
  const hint = offeringHint(hit.typically_offered, term, hit.code);
  return (
    <li className="add-result" data-course-id={hit.course_id}>
      <div className="req-head">
        <b>{hit.code}</b> <span>{hit.title}</span> <span className="muted">{hit.credits} cr</span>
      </div>
      {onRecord && <p className="small muted" data-testid="on-record">Already on your record.</p>}
      {countsLine && <p className="small" data-testid="would-count">{countsLine}</p>}
      {prereqLine && <p className="small muted" data-testid="result-prereq">{prereqLine}</p>}
      {hint && (
        <p className="small muted" data-testid="offering">
          {hint.text}
          {hint.warning && <span className="prereq-warning"> {hint.warning}</span>}
        </p>
      )}
      {!onRecord && (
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
            disabled={already || full}
            onClick={() => onAdd({ course_id: hit.course_id, term, credits, code: hit.code, title: hit.title })}
          >
            {already ? "In this term" : "Add"}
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
  // Courses on the record, and those already in the term, are never candidates: the API refuses
  // the whole would-count request when one is on the record.
  const record = useQuery({ queryKey: RECORD_KEY, queryFn: getRecord });
  const recorded = new Set((record.data?.entries ?? []).map((e) => e.course_id));
  const inTerm = new Set(draft.entries.filter((e) => e.term === term).map((e) => e.course_id));
  const candidates = record.data
    ? results.filter((hit) => !recorded.has(hit.course_id) && !inTerm.has(hit.course_id))
    : [];
  const base = projectBody(draft);
  const counts = useWouldCount(
    term && candidates.length > 0
      ? {
          programs: base?.programs ?? [],
          entries: base?.entries ?? [],
          candidates: candidates.map((hit) => ({ course_id: hit.course_id, term })),
        }
      : null,
  );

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
          {counts.isError && !isHandledElsewhere(counts.error) && (
            <p className="form-error" role="alert" data-testid="would-count-error">{messageOf(counts.error)}</p>
          )}
          {results.length > 0 && term && (
            <ul className="add-results">
              {results.map((hit) => {
                const r = counts.data?.results.find((x) => x.course_id === hit.course_id);
                const countsLine = r
                  ? r.counts_toward.length > 0
                    ? `Would count toward: ${r.counts_toward.map((c) => c.label).join("; ")}`
                    : "Would count toward: nothing outstanding."
                  : null;
                return (
                  <Result
                    key={`${hit.course_id}-${term}`}
                    hit={hit}
                    term={term}
                    draft={draft}
                    countsLine={countsLine}
                    prereqLine={r ? prereqText(r.prereq.result, r.prereq.note) : null}
                    onRecord={recorded.has(hit.course_id)}
                    onAdd={onAdd}
                  />
                );
              })}
            </ul>
          )}
          {term && q.trim().length >= 2 && search.data?.length === 0 && <p className="muted">No courses found.</p>}
        </>
      )}
    </section>
  );
}
