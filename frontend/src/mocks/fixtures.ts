// Mock fixtures: synthetic users only, typed with the real response types so `tsc` checks them
// (docs/spec.md → Frontend structure → Types, Dev server and mock mode).

import type { DemoAccounts, Me } from "../api/types";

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
