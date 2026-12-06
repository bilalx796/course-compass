// *Add several courses* (docs/spec.md → Frontend structure → Step 2b; API → Paste courses). The
// student pastes lines, checks a preview and saves the ticked rows in one all-or-nothing request.
// The pasted text lives only in this component's state; nothing is cached.

import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useBlocker } from "react-router-dom";
import { isApiError, isHandledElsewhere } from "../../api/errors";
import { addEntries, parseCourses } from "../../api/record";
import {
  GRADES,
  type EntryStatus,
  type Grade,
  type ParsedCourse,
  type ParseResult,
  type RecordEntryIn,
} from "../../api/types";
import { ConfirmDialog } from "../ConfirmDialog";
import { creditsProblem, NO_TERM, termValue, type TermInput } from "./fields";
import { formatCredits, invalidateAfterRecordWrite, messageOf } from "./queries";
import { TermField } from "./TermField";

const PLACEHOLDER =
  "Paste lines from your DARS report or transcript, or type one course per line, written as your transcript writes it, with its grade:\nCOMP SCI 300 A\nMATH 221 AB\nSTAT 240";
const HELP =
  "You'll choose the term on the next step. Only the courses you confirm are saved. Courses outside the subjects we cover show as not found.";
export const LEAVE_PROMPT = "You have courses that aren't saved yet. Leave anyway?";

interface Row {
  key: number; // React key and error key; never the array index
  course: ParsedCourse;
  ticked: boolean;
  term: TermInput;
  status: EntryStatus | "";
  grade: Grade | "";
  creditsText: string;
}

type Errors = Record<number, Record<string, string>>; // row key → field → message

const variable = (course: ParsedCourse) => course.credits_min !== course.credits_max;

/** The record form's rules for one ticked row, plus a status (Step 2b). */
function rowProblems(row: Row): Record<string, string> {
  const problems: Record<string, string> = {};
  const term = termValue(row.term);
  if (term.problem) problems.term = term.problem;
  if (row.status === "") problems.status = "Choose a status.";
  if (row.status === "completed" && row.grade === "") problems.grade = "Choose a grade.";
  if (variable(row.course)) {
    const problem = creditsProblem(row.creditsText, {
      min: row.course.credits_min,
      max: row.course.credits_max,
    });
    if (problem) problems.credits = problem;
  }
  return problems;
}

/** Only called for a row with no problems. */
function rowBody(row: Row): RecordEntryIn {
  const grade = row.status === "completed" ? (row.grade as Grade) : null;
  return {
    course_id: row.course.course_id,
    term: termValue(row.term).code as string,
    status: row.status as EntryStatus,
    grade,
    credits: variable(row.course) ? Number(row.creditsText) : row.course.credits_min,
    at_uw: grade !== "T", // T credit is never taken at UW–Madison (Step 2b)
  };
}

export function PasteCourses({ onClose }: { onClose: () => void }) {
  const nextKey = useRef(0);
  const [text, setText] = useState("");
  const [textError, setTextError] = useState<string | null>(null);
  const [found, setFound] = useState<ParseResult | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [setAllTerm, setSetAllTerm] = useState<TermInput>(NO_TERM);
  const [setAllStatus, setSetAllStatus] = useState<EntryStatus | "">("");
  const [errors, setErrors] = useState<Errors>({});
  const [topError, setTopError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<null | "cancel" | "find">(null);
  const leavingOnPurpose = useRef(false);

  // ---- unsaved preview: a preview with at least one ticked row ----------------------------------
  const dirty = rows.some((row) => row.ticked);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !leavingOnPurpose.current && currentLocation.pathname !== nextLocation.pathname,
  );
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = ""; // the browser shows its own prompt
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  // ---- finding courses --------------------------------------------------------------------------
  // The pasted text is never a mutation's `variables` (the mutation cache would keep it after the
  // card closes): mutationFn reads the box's current state, and gcTime 0 drops the mutation at once.
  const parse = useMutation({
    mutationFn: () => parseCourses(text),
    gcTime: 0,
    onSuccess: (result) => {
      setFound(result);
      setRows(
        result.courses.map((course) => ({
          key: nextKey.current++,
          course,
          ticked: !course.in_record,
          term: NO_TERM,
          status: course.grade ? "completed" : "",
          grade: course.grade ?? "",
          creditsText: formatCredits(course.credits_min),
        })),
      );
      setSetAllTerm(NO_TERM);
      setSetAllStatus("");
      setErrors({});
      setTopError(null);
    },
    onError: (error) => {
      if (isHandledElsewhere(error)) return;
      setTextError(
        isApiError(error) && error.status === 422 && error.fields?.text
          ? error.fields.text
          : messageOf(error),
      );
    },
  });

  function find() {
    setTextError(null);
    parse.mutate();
  }

  // ---- saving -----------------------------------------------------------------------------------
  const save = useMutation({
    mutationFn: ({ bodies }: { sent: number[]; bodies: RecordEntryIn[] }) => addEntries(bodies),
    onSuccess: () => {
      invalidateAfterRecordWrite();
      leavingOnPurpose.current = true;
      onClose();
    },
    onError: (error, { sent }) => {
      if (isHandledElsewhere(error)) return;
      if (isApiError(error) && error.status === 422 && error.fields) {
        // "<i>.<field>" names the i-th SENT row, not the i-th preview row.
        const byRow: Errors = {};
        const rest: string[] = [];
        for (const [name, message] of Object.entries(error.fields)) {
          const match = /^(\d+)\.(\w+)$/.exec(name);
          const key = match ? sent[Number(match[1])] : undefined;
          if (match && key !== undefined) byRow[key] = { ...byRow[key], [match[2]]: message };
          else rest.push(message);
        }
        setErrors(byRow);
        setTopError(rest.length > 0 ? rest.join(" ") : messageOf(error));
        return;
      }
      setTopError(messageOf(error)); // 409 and the rest: nothing saved, the preview stays
    },
  });

  const ticked = rows.filter((row) => row.ticked);

  function add(event: FormEvent) {
    event.preventDefault();
    setTopError(null);
    const problems: Errors = {};
    for (const row of ticked) {
      const rowFound = rowProblems(row);
      if (Object.keys(rowFound).length > 0) problems[row.key] = rowFound;
    }
    setErrors(problems);
    if (Object.keys(problems).length > 0) return;
    save.mutate({ sent: ticked.map((row) => row.key), bodies: ticked.map(rowBody) });
  }

  // ---- editing rows -----------------------------------------------------------------------------
  const update = (key: number, change: Partial<Row>) =>
    setRows((all) => all.map((row) => (row.key === key ? { ...row, ...change } : row)));

  function applyTerm(term: TermInput) {
    setSetAllTerm(term);
    setRows((all) => all.map((row) => (row.ticked ? { ...row, term } : row)));
  }

  function applyStatus(status: EntryStatus | "") {
    setSetAllStatus(status);
    if (status === "") return;
    setRows((all) => all.map((row) => (row.ticked ? { ...row, status } : row)));
  }

  const error = (row: Row, field: string) =>
    errors[row.key]?.[field] ? (
      <small className="field-error" data-testid={`error-${field}`}>
        {errors[row.key][field]}
      </small>
    ) : null;

  // ---- render -----------------------------------------------------------------------------------
  const busy = parse.isPending || save.isPending;
  return (
    <section className="card paste-courses" data-testid="paste-courses">
      <h2>Add several courses</h2>
      <textarea
        aria-label="Course lines"
        rows={8}
        value={text}
        placeholder={PLACEHOLDER}
        onChange={(event) => setText(event.target.value)}
        data-testid="paste-text"
      />
      <p className="muted small" data-testid="paste-help">
        {HELP}
      </p>
      {textError && (
        <p className="form-error" role="alert" data-testid="paste-text-error">
          {textError}
        </p>
      )}
      <div className="actions">
        <button
          type="button"
          className="btn primary"
          disabled={text.trim() === "" || busy}
          onClick={() => (dirty ? setConfirm("find") : find())}
        >
          {parse.isPending ? "Finding…" : "Find courses"}
        </button>
        <button type="button" className="btn" onClick={() => (dirty ? setConfirm("cancel") : onClose())}>
          Cancel
        </button>
      </div>

      {found && (
        <form onSubmit={add} noValidate data-testid="paste-preview">
          {rows.length === 0 ? (
            <p className="notice" data-testid="paste-none">
              No course codes found. Add courses one at a time instead.
            </p>
          ) : (
            <>
              <div className="set-all" data-testid="set-all">
                <span>Set all to:</span>
                <TermField
                  name="set-all-term"
                  ariaLabel="Term for all ticked courses"
                  label="Term"
                  value={setAllTerm}
                  onChange={applyTerm}
                />
                <select
                  aria-label="Status for all ticked courses"
                  value={setAllStatus}
                  onChange={(event) => applyStatus(event.target.value as EntryStatus | "")}
                >
                  <option value="">Status</option>
                  <option value="completed">Completed</option>
                  <option value="in_progress">In Progress</option>
                </select>
              </div>
              {topError && (
                <p className="form-error" role="alert" data-testid="paste-error">
                  {topError}
                </p>
              )}
              <table className="paste-rows">
                <thead>
                  <tr>
                    <th scope="col">
                      <span className="visually-hidden">Add</span>
                    </th>
                    <th scope="col">Course</th>
                    <th scope="col">Term</th>
                    <th scope="col">Status</th>
                    <th scope="col">Grade</th>
                    <th scope="col">Credits</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <PreviewRow key={row.key} row={row} update={update} error={error} />
                  ))}
                </tbody>
              </table>
            </>
          )}
          {found.unknown.length > 0 && (
            <p className="muted" data-testid="paste-unknown">
              Not found: {found.unknown.join(", ")}
            </p>
          )}
          {found.truncated && (
            <p className="muted" data-testid="paste-truncated">
              Only the first 60 courses are shown.
            </p>
          )}
          {rows.length > 0 && (
            <div className="actions">
              <button type="submit" className="btn primary" disabled={ticked.length === 0 || busy}>
                {save.isPending
                  ? "Adding…"
                  : `Add ${ticked.length} ${ticked.length === 1 ? "course" : "courses"}`}
              </button>
            </div>
          )}
        </form>
      )}

      <ConfirmDialog
        open={confirm !== null}
        title="Discard these courses?"
        text="Nothing has been saved. Are you sure you want to discard the courses found?"
        confirmLabel="Discard"
        onConfirm={() => {
          const what = confirm;
          setConfirm(null);
          if (what === "cancel") onClose();
          else find();
        }}
        onCancel={() => setConfirm(null)}
        testId="discard-courses"
      />
      <ConfirmDialog
        open={blocker.state === "blocked"}
        title="Leave without saving?"
        text={LEAVE_PROMPT}
        confirmLabel="Leave"
        onConfirm={() => blocker.proceed?.()}
        onCancel={() => blocker.reset?.()}
        testId="leave-prompt"
      />
    </section>
  );
}

function PreviewRow({
  row,
  update,
  error,
}: {
  row: Row;
  update: (key: number, change: Partial<Row>) => void;
  error: (row: Row, field: string) => JSX.Element | null;
}) {
  const { course } = row;
  const code = course.code;
  return (
    <tr data-course={code} data-testid="paste-row">
      <td>
        <input
          type="checkbox"
          aria-label={`Add ${code}`}
          checked={row.ticked}
          onChange={(event) => update(row.key, { ticked: event.target.checked })}
        />
      </td>
      <td>
        <b>{code}</b> {course.title}
        {!course.active && <span className="inactive"> · no longer in the catalog</span>}
        {course.in_record && (
          <div className="muted small" data-testid="in-record">
            Already on your record
          </div>
        )}
      </td>
      <td>
        <TermField
          name={`term-${row.key}`}
          ariaLabel={`Term for ${code}`}
          value={row.term}
          onChange={(term) => update(row.key, { term })}
        />
        {error(row, "term")}
      </td>
      <td>
        <fieldset className="row-status">
          <legend className="visually-hidden">Status for {code}</legend>
          <label className="inline">
            <input
              type="radio"
              name={`status-${row.key}`}
              checked={row.status === "completed"}
              onChange={() => update(row.key, { status: "completed" })}
            />
            Completed
          </label>
          <label className="inline">
            <input
              type="radio"
              name={`status-${row.key}`}
              checked={row.status === "in_progress"}
              onChange={() => update(row.key, { status: "in_progress" })}
            />
            In Progress
          </label>
        </fieldset>
        {error(row, "status")}
      </td>
      <td>
        {row.status === "completed" && (
          <select
            aria-label={`Grade for ${code}`}
            value={row.grade}
            onChange={(event) => update(row.key, { grade: event.target.value as Grade | "" })}
          >
            <option value="">Grade</option>
            {GRADES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        )}
        {error(row, "grade")}
      </td>
      <td>
        {variable(course) ? (
          <input
            aria-label={`Credits for ${code}`}
            inputMode="decimal"
            size={4}
            value={row.creditsText}
            onChange={(event) => update(row.key, { creditsText: event.target.value })}
          />
        ) : (
          <span>{formatCredits(course.credits_min)}</span>
        )}
        {error(row, "credits")}
        {error(row, "at_uw")}
        {error(row, "course_id")}
      </td>
    </tr>
  );
}
