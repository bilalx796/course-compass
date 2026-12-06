// The record form, for both *Add a course* and *Edit* (docs/spec.md → Frontend structure → Step 2 →
// Record form). It enforces the record rules by its structure and leaves every other rule to the
// server, whose 422 `fields` messages show under the matching input.

import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";
import { getCourse } from "../../api/courses";
import { isApiError, isHandledElsewhere } from "../../api/errors";
import { addEntry, editEntry } from "../../api/record";
import {
  GRADES,
  type CourseSearchResult,
  type EntryStatus,
  type Grade,
  type RecordEntry,
  type RecordEntryIn,
} from "../../api/types";
import { currentTerm, formatTerm, makeTerm, recentTerms, SEASONS, type Season, parseTerm } from "../../lib/terms";
import { CoursePicker } from "./CoursePicker";
import { courseKey, formatCredits, invalidateAfterRecordWrite, messageOf } from "./queries";

const OLDER = "older";
const T_MESSAGE = "A T credit is not taken at UW–Madison: untick this box.";

interface Range {
  min: number;
  max: number;
}

/** A credits value is a number in range with at most one decimal place (API → Conventions). */
function creditsProblem(text: string, range: Range): string | null {
  const value = Number(text);
  const ok =
    /^\d+(\.\d)?$/.test(text.trim()) && value >= range.min && value <= range.max;
  return ok ? null : `Enter a number from ${formatCredits(range.min)} to ${formatCredits(range.max)}.`;
}

type Props =
  | { mode: "add"; onDone: () => void }
  | { mode: "edit"; entry: RecordEntry; onDone: () => void };

export function RecordForm(props: Props) {
  const entry = props.mode === "edit" ? props.entry : null;
  const recent = useMemo(() => recentTerms(), []);
  const now = recent[0];

  // ---- state ------------------------------------------------------------------------------------
  const [course, setCourse] = useState<CourseSearchResult | null>(null);
  const [status, setStatus] = useState<EntryStatus>(entry?.status ?? "completed");
  const startsOlder = entry !== null && !recent.includes(entry.term);
  const [termChoice, setTermChoice] = useState<string>(
    entry ? (startsOlder ? OLDER : entry.term) : "",
  );
  const olderStart = entry && startsOlder ? parseTerm(entry.term) : null;
  const [olderSeason, setOlderSeason] = useState<Season>(olderStart?.season ?? "Fall");
  const [olderYear, setOlderYear] = useState<string>(olderStart ? String(olderStart.year) : "");
  const [grade, setGrade] = useState<Grade | "">(entry?.grade ?? "");
  const [creditsText, setCreditsText] = useState<string>(
    entry ? formatCredits(entry.credits) : "",
  );
  const [atUw, setAtUw] = useState<boolean>(entry?.at_uw ?? true);
  const [submitted, setSubmitted] = useState(false);
  const [serverFields, setServerFields] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);

  // ---- credits range ----------------------------------------------------------------------------
  // Edit: from course detail, retry: false so one failure shows the read-only fallback at once.
  const detail = useQuery({
    queryKey: courseKey(entry?.course_id ?? ""),
    queryFn: () => getCourse(entry!.course_id),
    enabled: entry !== null,
    retry: false,
  });
  const range: Range | null = entry
    ? detail.data
      ? { min: detail.data.credits_min, max: detail.data.credits_max }
      : null
    : course
      ? { min: course.credits_min, max: course.credits_max }
      : null;
  const creditsEditable = range !== null && range.min !== range.max;

  // ---- the term ---------------------------------------------------------------------------------
  function termValue(): { code: string | null; problem: string | null } {
    if (termChoice === "") return { code: null, problem: "Choose a term." };
    if (termChoice !== OLDER) return { code: termChoice, problem: null };
    const code = /^\d{4}$/.test(olderYear.trim())
      ? makeTerm(olderSeason, Number(olderYear))
      : null;
    if (code === null) return { code: null, problem: "Enter a four-digit year." };
    if (code > currentTerm()) {
      return { code: null, problem: "That term hasn't started; future courses belong in a plan." };
    }
    return { code, problem: null };
  }

  // ---- validation -------------------------------------------------------------------------------
  const term = termValue();
  const live: Record<string, string> = {};
  if (creditsEditable && range) {
    const problem = creditsProblem(creditsText, range);
    if (problem) live.credits = problem;
  }
  if (status === "completed" && grade === "T" && atUw) live.at_uw = T_MESSAGE;

  const required: Record<string, string> = {};
  if (!entry && !course) required.course_id = "Choose a course.";
  if (term.problem) required.term = term.problem;
  if (status === "completed" && grade === "") required.grade = "Choose a grade.";

  const shown: Record<string, string> = { ...serverFields, ...(submitted ? required : {}), ...live };

  // ---- sending ----------------------------------------------------------------------------------
  const save = useMutation({
    mutationFn: (body: RecordEntryIn) =>
      entry ? editEntry(entry.id, body) : addEntry(body),
    onSuccess: () => {
      invalidateAfterRecordWrite();
      props.onDone();
    },
    onError: (error) => {
      // An old session's answer, or user_mismatch (the account notice shows it; the page is hidden).
      if (isHandledElsewhere(error)) return;
      if (isApiError(error) && error.status === 422 && error.fields) {
        setServerFields(error.fields);
      }
      setFormError(messageOf(error));
    },
  });

  function credits(): number {
    if (creditsEditable) return Number(creditsText);
    if (entry) return entry.credits; // fixed course, or the range isn't known (yet)
    return (range as Range).min; // add, fixed-credit course
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    setServerFields({});
    setFormError(null);
    if (Object.keys(required).length > 0 || Object.keys(live).length > 0) return;
    save.mutate({
      course_id: entry ? entry.course_id : (course as CourseSearchResult).course_id,
      term: term.code as string,
      status,
      grade: status === "completed" ? (grade as Grade) : null,
      credits: credits(),
      at_uw: atUw,
    });
  }

  function pick(next: CourseSearchResult) {
    setCourse(next);
    setCreditsText(formatCredits(next.credits_min)); // pre-filled with credits_min
  }

  const error = (field: string) =>
    shown[field] ? (
      <small className="field-error" data-testid={`error-${field}`}>
        {shown[field]}
      </small>
    ) : null;

  // ---- render -----------------------------------------------------------------------------------
  return (
    <form className="card record-form" onSubmit={onSubmit} data-testid="record-form" noValidate>
      <h2>{entry ? `Edit ${entry.code}, ${entry.term_name}` : "Add a course"}</h2>

      {entry ? (
        <p className="selected-course">
          <b>{entry.code}</b> {entry.title}
        </p>
      ) : course ? (
        <p className="selected-course" data-testid="selected-course">
          <b>{course.code}</b> {course.title} · {course.credits} cr
          {!course.active && <span className="inactive"> · no longer in the catalog.</span>}{" "}
          <button type="button" className="link" onClick={() => setCourse(null)}>
            Change
          </button>
        </p>
      ) : (
        <CoursePicker onPick={pick} error={shown.course_id} />
      )}
      {entry && error("course_id")}

      <fieldset className="field">
        <legend>Status</legend>
        <label className="inline">
          <input
            type="radio"
            name="status"
            value="completed"
            checked={status === "completed"}
            onChange={() => setStatus("completed")}
          />
          Completed
        </label>
        <label className="inline">
          <input
            type="radio"
            name="status"
            value="in_progress"
            checked={status === "in_progress"}
            onChange={() => setStatus("in_progress")}
          />
          In Progress
        </label>
      </fieldset>

      <div className="field">
        <label htmlFor="term">Term</label>
        <select
          id="term"
          name="term"
          value={termChoice}
          onChange={(event) => setTermChoice(event.target.value)}
        >
          <option value="">Choose a term</option>
          {recent.map((code) => (
            <option key={code} value={code}>
              {formatTerm(code)}
              {code === now ? " (current)" : ""}
            </option>
          ))}
          <option value={OLDER}>Older term…</option>
        </select>
        {termChoice === OLDER && (
          <div className="older-term">
            <select
              name="older-season"
              aria-label="Season"
              value={olderSeason}
              onChange={(event) => setOlderSeason(event.target.value as Season)}
            >
              {SEASONS.map((season) => (
                <option key={season} value={season}>
                  {season}
                </option>
              ))}
            </select>
            <input
              name="older-year"
              aria-label="Year"
              inputMode="numeric"
              placeholder="Year"
              value={olderYear}
              onChange={(event) => setOlderYear(event.target.value)}
            />
          </div>
        )}
        {error("term")}
      </div>

      {status === "completed" && (
        <div className="field">
          <label htmlFor="grade">Grade</label>
          <select
            id="grade"
            name="grade"
            value={grade}
            onChange={(event) => setGrade(event.target.value as Grade | "")}
          >
            <option value="">Choose a grade</option>
            {GRADES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
          {error("grade")}
        </div>
      )}

      <div className="field">
        <label htmlFor="credits">Credits</label>
        {creditsEditable ? (
          <input
            id="credits"
            name="credits"
            inputMode="decimal"
            value={creditsText}
            onChange={(event) => setCreditsText(event.target.value)}
            aria-invalid={Boolean(shown.credits)}
          />
        ) : entry && range === null ? (
          <div className="readonly" data-testid="credits-readonly">
            <span>{formatCredits(entry.credits)}</span>{" "}
            {detail.isError && !isHandledElsewhere(detail.error) ? (
              <>
                <span className="form-error">{messageOf(detail.error)}</span>{" "}
                <button type="button" className="btn" onClick={() => void detail.refetch()}>
                  Retry
                </button>
              </>
            ) : (
              <span className="muted">Loading credit range…</span>
            )}
          </div>
        ) : range ? (
          <span className="readonly" data-testid="credits-fixed">
            {formatCredits(entry ? entry.credits : range.min)}
          </span>
        ) : (
          <span className="muted">Choose a course first.</span>
        )}
        {error("credits")}
      </div>

      <div className="field">
        <label className="inline">
          <input
            type="checkbox"
            name="at_uw"
            checked={atUw}
            onChange={(event) => setAtUw(event.target.checked)}
          />
          Taken at UW–Madison
        </label>
        {error("at_uw")}
      </div>

      {formError && (
        <p className="form-error" role="alert" data-testid="form-error">
          {formError}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="btn primary" disabled={save.isPending}>
          {entry ? "Save" : "Add to record"}
        </button>
        {entry && (
          <button type="button" className="btn" onClick={props.onDone}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
