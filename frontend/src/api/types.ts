// The names the code imports, as aliases of the types generated from the API's OpenAPI document
// (docs/spec.md → Frontend structure → Types). Never from the mock-ups. After an API change:
// export openapi.json, `npm run gen:types`, commit both.

import type { components } from "./generated";

type Schemas = components["schemas"];

/** GET /api/me, and the body of sign-in and sign-up. */
export type Me = Schemas["Me"];
export type Role = Me["role"];

/** GET /api/demo-accounts; `password` is null when the server has no demo seed file. */
export type DemoAccounts = Schemas["DemoAccounts"];

/** One item of GET /api/program-names (a bare array); `slug` is null without a published document. */
export type ProgramName = Schemas["ProgramName"];

// ---- courses (API → Courses) --------------------------------------------------------------------

/** One result of GET /api/courses/search. `credits` is display text ("3", "1–3"). */
export type CourseSearchResult = Schemas["CourseHit"];

/** GET /api/courses/{course_id}. */
export type CourseDetail = Schemas["CourseDetail"];

// ---- record (API → Record; Data model → Record entries) -----------------------------------------

/** The body of POST /api/record, and of PATCH (which always sends all six fields). */
export type RecordEntryIn = Schemas["RecordIn"];

export type Grade = NonNullable<RecordEntryIn["grade"]>;
export type EntryStatus = RecordEntryIn["status"];

/** The 16 allowed grades, in the order of Program rules → Grades: the grade select's options. */
export const GRADES = [
  "A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P", "T", "U", "N", "W", "I", "NR",
] as const satisfies readonly Grade[];

// Both ways: a grade the API adds that this list lacks fails here too.
type MissingGrades = Exclude<Grade, (typeof GRADES)[number]>;
const allGradesListed: [MissingGrades] extends [never] ? true : MissingGrades = true;
void allGradesListed;

/**
 * One entry of GET /api/record. Until the API tightens it (docs/spec.md → Types, open for Bilal),
 * the response model types `status` and `grade` as plain strings although only RecordIn's values
 * occur, so they are narrowed here by hand.
 */
export type RecordEntry = Omit<Schemas["RecordOut"], "status" | "grade"> & {
  status: EntryStatus;
  grade: Grade | null;
};

/** GET /api/record */
export type RecordList = Omit<Schemas["RecordList"], "entries"> & { entries: RecordEntry[] };

/**
 * One row of POST /api/record/parse (API → Paste courses). `grade` is one of the parse's grade
 * words, all of them record grades, so it is narrowed by hand like RecordEntry's.
 */
export type ParsedCourse = Omit<Schemas["ParsedCourse"], "grade"> & { grade: Grade | null };

/** POST /api/record/parse: what was found; nothing is saved. */
export type ParseResult = Omit<Schemas["ParseOut"], "courses"> & { courses: ParsedCourse[] };

/** GET /api/discovery's `view`: `close` (≥ 60%, the default) or `related`. */
export type DiscoveryView = "close" | "related";

// ---- programs and audit (API → Programs and audit; Program rules → Engine interface) -----------

/** One item of GET /api/programs: a published program. */
export type ProgramSummary = Schemas["ProgramSummary"];

/** GET /api/audit/{slug}: the engine's output, shown as sent. */
export type ProgramAudit = Schemas["ProgramAudit"];
export type NodeResult = Schemas["NodeResult"];
export type AuditStatus = ProgramAudit["status"];
export type AuditFlag = ProgramAudit["flags"][number];

/** GET /api/discovery: cards (≥ 60%, sorted by the engine) and hidden programs with reasons. */
export type Discovery = Schemas["Discovery"];

// ---- advisor (AI pipeline → Checking the answer) ----------------------------------------------

/** POST /api/advisor/ask: 200 for answered, incomplete and unavailable alike. */
export type AdvisorAnswer = Schemas["AdvisorAnswer"];
export type AdvisorPlan = Schemas["PlanCard"];
export type AdvisorCitation = Schemas["AdvisorCitation"];

// ---- plans (API → Plans; Projection and would-count-toward) -----------------------------------

export type PlanIn = Schemas["PlanIn"];
export type PlanEntryIn = Schemas["PlanEntryIn"];
export type PlanOut = Schemas["PlanOut"];
export type PlanSummary = Schemas["PlanSummary"];
export type ProjectIn = Schemas["ProjectIn"];
export type Projection = Schemas["Projection"];
export type PrereqResult = Schemas["PrereqResult"];
export type PrereqStatus = PrereqResult["result"];
export type WouldCountIn = Schemas["WouldCountIn"];
export type WouldCount = Schemas["WouldCount"];

// ---- admin: rules and imports (API → Admin: rules; AI pipeline → Import flow) ------------------

export type AdminProgram = Schemas["AdminProgram"];
export type VersionSummary = Schemas["VersionSummary"];
export type VersionDetail = Schemas["VersionDetail"];
export type ImportRow = Schemas["ImportRow"];
export type ImportIn = Schemas["ImportIn"];
export type DraftIn = Schemas["DraftIn"];
export type BatchStarted = Schemas["BatchStarted"];
export type ImportStarted = Schemas["ImportStarted"];
export type Highlights = Schemas["Highlights"];
export type DemoAudit = Schemas["DemoAudit"];

/**
 * One `validation.errors` item as the API sends it (docs/spec.md → Validation; Step 7b → Error
 * type). Written by hand: the generated type has the wrong shape, because the backend's
 * `ValidationError` shares its name with FastAPI's.
 */
export interface RuleError {
  check: string;
  where: string;
  message: string;
}

/** `validation.unsure` and `validation.warnings` items (backend `rules_store.review`). */
export interface UnsureItem {
  where: string;
  id: string;
  reason: string | null;
}

export interface OverlapWarning {
  key: string;
  node_id: string;
  message: string;
}

/** One of `test_audit`'s two runs: a status and X/Y, or the engine's error. */
export interface TestRun {
  status?: AuditStatus;
  x_of_y?: { x: number; y: number };
  error?: string;
}

export interface TestAudit {
  empty_record: TestRun;
  every_named_course: TestRun;
}

/**
 * The import form's program block (Program rules → Program document format). The API types it as
 * a plain object (`program_form`), so the fields are written out here.
 */
export interface ProgramForm {
  slug: string;
  name: string;
  declared_name: string;
  type: "major" | "certificate";
  catalog_year: string;
  source_url: string;
  scope_note: string;
}

/** The error format (API → Conventions); the OpenAPI document doesn't describe it. */
export interface ErrorBody {
  error: {
    code: string;
    message: string;
    fields?: Record<string, string>;
  };
}
