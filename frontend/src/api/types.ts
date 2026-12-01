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

/** The error format (API → Conventions). */
export interface ErrorBody {
  error: {
    code: string;
    message: string;
    fields?: Record<string, string>;
  };
}
