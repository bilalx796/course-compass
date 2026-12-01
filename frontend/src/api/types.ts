// Response types, written by hand from docs/spec.md (API → Endpoints). Never from the mock-ups.
// Later steps add their own types here; generation from OpenAPI is decided at API integration.

export type Role = "student" | "admin";

/** GET /api/me, and the body of sign-in and sign-up. */
export interface Me {
  id: number;
  username: string;
  role: Role;
  declared_programs: string[];
  is_demo: boolean;
}

/** GET /api/demo-accounts */
export interface DemoAccounts {
  password: string;
  accounts: { username: string }[];
}

/** One item of GET /api/program-names (a bare array); `slug` is null without a published document. */
export interface ProgramName {
  name: string;
  slug: string | null;
}

// ---- courses (API → Courses) --------------------------------------------------------------------

/** One result of GET /api/courses/search. `credits` is display text ("3", "1–3"). */
export interface CourseSearchResult {
  course_id: string;
  code: string;
  title: string;
  credits: string;
  credits_min: number;
  credits_max: number;
  typically_offered: string | null;
  active: boolean;
  last_taught: string | null;
}

/** GET /api/courses/{course_id}: the advisor's get_course fields plus the credit range. */
export interface CourseDetail {
  code: string;
  all_codes: string[];
  title: string;
  credits: string;
  credits_min: number;
  credits_max: number;
  description: string | null;
  requisites_text: string | null;
  typically_offered: string | null;
  breadths: unknown;
  level: unknown;
  last_taught: string | null;
  active: boolean;
}

// ---- record (API → Record; Data model → Record entries) -----------------------------------------

/** The 16 allowed grades, in the order of Program rules → Grades. */
export const GRADES = [
  "A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P", "T", "U", "N", "W", "I", "NR",
] as const;
export type Grade = (typeof GRADES)[number];

export type EntryStatus = "completed" | "in_progress";

export interface RecordEntry {
  id: number;
  course_id: string;
  code: string;
  title: string;
  term: string;
  term_name: string;
  status: EntryStatus;
  grade: Grade | null;
  credits: number;
  at_uw: boolean;
}

/** GET /api/record */
export interface RecordList {
  entries: RecordEntry[];
  credits_entered: { completed: number; in_progress: number };
}

/** The body of POST /api/record, and of PATCH (which always sends all six fields). */
export interface RecordEntryIn {
  course_id: string;
  term: string;
  status: EntryStatus;
  grade: Grade | null;
  credits: number;
  at_uw: boolean;
}

/** The error format (API → Conventions). */
export interface ErrorBody {
  error: {
    code: string;
    message: string;
    fields?: Record<string, string>;
  };
}
