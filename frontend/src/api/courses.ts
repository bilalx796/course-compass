// Course endpoints (docs/spec.md → API → Courses). A course_id goes into a path as one segment,
// encoded, so any character it holds stays inside that segment (Frontend structure → Step 2).

import { api } from "./api";
import type { CourseDetail, CourseSearchResult } from "./types";

export const PICKER_LIMIT = 10;

export function searchPicker(q: string): Promise<CourseSearchResult[]> {
  const query = new URLSearchParams({ q, mode: "picker", limit: String(PICKER_LIMIT) });
  return api<CourseSearchResult[]>(`/api/courses/search?${query}`);
}

export function getCourse(courseId: string): Promise<CourseDetail> {
  return api<CourseDetail>(`/api/courses/${encodeURIComponent(courseId)}`);
}

/** The planner's *Add a course* (the advisor's `search_courses` rules: active, recently taught). */
export function searchCatalog(q: string): Promise<CourseSearchResult[]> {
  const query = new URLSearchParams({ q, mode: "catalog", limit: String(PICKER_LIMIT) });
  return api<CourseSearchResult[]>(`/api/courses/search?${query}`);
}
