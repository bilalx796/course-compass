// Mock fixtures: synthetic users only, typed with the real response types so `tsc` checks them
// (docs/spec.md → Frontend structure → Types, Dev server and mock mode).

import type {
  CourseDetail,
  CourseSearchResult,
  DemoAccounts,
  Me,
  ProgramName,
  RecordEntryIn,
} from "../api/types";

/** In every mocks/ file, so a scan of a build finds any bundled mock code. */
export const MOCK_MARKER = "cc-mock-fixture-only";

/** Mock only. Not the seed's demo password. */
export const MOCK_PASSWORD = "mock-only-password";

export interface MockUser extends Me {
  password: string;
  note: string;
}

export const MOCK_USERS = [
  {
    id: 101,
    username: "mock_student_a",
    role: "student",
    declared_programs: [],
    is_demo: true,
    password: MOCK_PASSWORD,
    note: `${MOCK_MARKER}: synthetic student A`,
  },
  {
    id: 102,
    username: "mock_student_b",
    role: "student",
    declared_programs: [],
    is_demo: true,
    password: MOCK_PASSWORD,
    note: `${MOCK_MARKER}: synthetic student B`,
  },
  {
    id: 201,
    username: "mock_admin",
    role: "admin",
    declared_programs: [],
    is_demo: false,
    password: MOCK_PASSWORD,
    note: `${MOCK_MARKER}: synthetic admin`,
  },
] satisfies MockUser[];

export function toMe(user: MockUser): Me {
  const { id, username, role, declared_programs, is_demo } = user;
  return { id, username, role, declared_programs, is_demo } satisfies Me;
}

export function demoAccounts(users: MockUser[]): DemoAccounts {
  return {
    password: MOCK_PASSWORD,
    accounts: users.filter((user) => user.is_demo).map((user) => ({ username: user.username })),
  } satisfies DemoAccounts;
}

// ---- step 2: courses, records, program names (docs/spec.md → Frontend structure → Step 2) -------

/**
 * Synthetic courses under the made-up subject MOCK, so no one reads them as UW data. They cover a
 * fixed-credit course, a variable-credit course (1–3), an inactive course, and two courses sharing
 * one code.
 */
export const MOCK_COURSES = [
  {
    course_id: "mock-100",
    code: "MOCK 100",
    title: "Mock Fixed-Credit Course",
    credits: "3",
    credits_min: 3,
    credits_max: 3,
    typically_offered: "Fall, Spring",
    active: true,
    last_taught: "Fall 2026",
  },
  {
    course_id: "mock-120",
    code: "MOCK 120",
    title: "Mock Second Fixed-Credit Course",
    credits: "4",
    credits_min: 4,
    credits_max: 4,
    typically_offered: "Fall",
    active: true,
    last_taught: "Fall 2026",
  },
  {
    course_id: "mock-210",
    code: "MOCK 210",
    title: "Mock Variable-Credit Seminar",
    credits: "1–3",
    credits_min: 1,
    credits_max: 3,
    typically_offered: "Spring",
    active: true,
    last_taught: "Spring 2026",
  },
  {
    course_id: "mock-305",
    code: "MOCK 305",
    title: "Mock Retired Course",
    credits: "3",
    credits_min: 3,
    credits_max: 3,
    typically_offered: null,
    active: false,
    last_taught: "Spring 2019",
  },
  {
    course_id: "mock-400-new",
    code: "MOCK 400",
    title: "Mock Shared-Code Course (current)",
    credits: "4",
    credits_min: 4,
    credits_max: 4,
    typically_offered: "Fall",
    active: true,
    last_taught: "Fall 2026",
  },
  {
    course_id: "mock-400-old",
    code: "MOCK 400",
    title: "Mock Shared-Code Course (earlier)",
    credits: "3",
    credits_min: 3,
    credits_max: 3,
    typically_offered: null,
    active: false,
    last_taught: "Fall 2020",
  },
] satisfies CourseSearchResult[];

export function courseDetail(course: CourseSearchResult): CourseDetail {
  return {
    course_id: course.course_id,
    code: course.code,
    all_codes: [course.code],
    title: course.title,
    credits: course.credits,
    credits_min: course.credits_min,
    credits_max: course.credits_max,
    description: `${MOCK_MARKER}: a synthetic course for mock mode.`,
    requisites_text: null,
    requisites_note: `${MOCK_MARKER}: requisites are not checked in mock mode.`,
    typically_offered: course.typically_offered,
    breadths: [],
    level: null,
    last_taught: course.last_taught,
    active: course.active,
  } satisfies CourseDetail;
}

/** Starting records: a few entries for student A, a different few for student B. */
export const MOCK_RECORDS: Record<number, RecordEntryIn[]> = {
  101: [
    { course_id: "mock-100", term: "1262", status: "completed", grade: "A", credits: 3, at_uw: true },
    { course_id: "mock-210", term: "1272", status: "in_progress", grade: null, credits: 2, at_uw: true },
  ],
  102: [
    { course_id: "mock-120", term: "1264", status: "completed", grade: "B", credits: 4, at_uw: true },
  ],
} satisfies Record<number, RecordEntryIn[]>;

/** The 13 names of docs/spec.md → Eligibility; only the CS major has a published document. */
export const MOCK_PROGRAM_NAMES = [
  "Computer Sciences major", "Mathematics major", "Statistics major", "Data Science major",
  "Computer Engineering major", "Applied Mathematics, Engineering, and Physics (AMEP)",
  "Computer Sciences certificate", "Mathematics certificate", "Statistics certificate",
  "Data Science certificate", "Engineering Data Analytics certificate",
  "Other major", "Other certificate",
].map((name) => ({
  name,
  slug: name === "Computer Sciences major" ? "cs-bs" : null,
})) satisfies ProgramName[];
