// The record form's course search (docs/spec.md → Frontend structure → Step 2 → Record form).

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { searchPicker } from "../../api/courses";
import type { CourseSearchResult } from "../../api/types";
import { isHandledElsewhere } from "../../api/errors";
import { messageOf, pickerKey } from "./queries";

const DEBOUNCE_MS = 250;
const MIN_QUERY = 2;

export function CoursePicker({
  onPick,
  error,
}: {
  onPick: (course: CourseSearchResult) => void;
  error?: string;
}) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");

  // Sent 250 ms after typing stops, and only for at least 2 characters.
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [text]);

  const enabled = q.length >= MIN_QUERY;
  const results = useQuery({
    queryKey: pickerKey(q),
    queryFn: () => searchPicker(q),
    enabled,
  });

  return (
    <div className="field picker">
      <label htmlFor="course-search">Course</label>
      <input
        id="course-search"
        name="course-search"
        placeholder="Search by code or title"
        value={text}
        onChange={(event) => setText(event.target.value)}
        aria-invalid={Boolean(error)}
        autoComplete="off"
      />
      {error && <small className="field-error" data-testid="error-course">{error}</small>}
      {enabled && (
        <div className="picker-results" data-testid="picker-results">
          {results.isPending && <p className="muted">Searching…</p>}
          {results.isError && !isHandledElsewhere(results.error) && <p className="form-error">{messageOf(results.error)}</p>}
          {results.data && results.data.length === 0 && <p className="muted">No courses found.</p>}
          {results.data && results.data.length > 0 && (
            <ul>
              {results.data.map((course) => (
                <li key={course.course_id}>
                  <button
                    type="button"
                    className="picker-result"
                    data-course-id={course.course_id}
                    onClick={() => onPick(course)}
                  >
                    <b>{course.code}</b> {course.title} · {course.credits} cr
                    {!course.active && (
                      <span className="inactive"> · no longer in the catalog.</span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
