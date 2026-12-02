// The mock transport: answers from fixtures with real Response objects, error bodies included
// (docs/spec.md → Frontend structure → Dev server and mock mode). It doesn't copy the API's
// validation rules; those are tested against the real API.

import type { Transport } from "../api/api";
import type { ErrorBody, RecordEntry, RecordEntryIn, RecordList } from "../api/types";
import { formatTerm } from "../lib/terms";
import {
  courseDetail,
  demoAccounts,
  MOCK_CERT_AUDIT,
  MOCK_CERT_NOT_WITH,
  MOCK_COURSES,
  MOCK_MAJOR_AUDIT,
  MOCK_MARKER,
  MOCK_PROGRAMS,
  MOCK_PROGRAM_NAMES,
  MOCK_RECORDS,
  MOCK_USERS,
  mockAdvisorAnswer,
  toMe,
  type AdvisorVariant,
  type MockUser,
} from "./fixtures";

const LATENCY_MS = 150;
const SESSION_KEY = "cc-mock-session"; // sessionStorage: survives a reload, per tab

// ---- the mock's users (sessionStorage, like the session and the records) ----------------------
// Kept across a reload with everyone signed up in mock mode, so a new sign-up never gets the id of
// an earlier account, and with it that account's record (Step 2 → Mocks for step 2).

const USERS_KEY = "cc-mock-users";
const FIRST_SIGNUP_ID = 1000;

function loadUsers(): MockUser[] {
  const saved = sessionStorage.getItem(USERS_KEY);
  return saved ? (JSON.parse(saved) as MockUser[]) : MOCK_USERS.map((user) => ({ ...user }));
}

const users: MockUser[] = loadUsers();

function saveUsers(): void {
  sessionStorage.setItem(USERS_KEY, JSON.stringify(users));
}

/** Higher than any id used in this tab: by a user, or as the owner of stored records. */
function nextUserId(): number {
  const recordOwners = Object.keys(loadRecords().byUser).map(Number);
  return Math.max(FIRST_SIGNUP_ID - 1, ...users.map((user) => user.id), ...recordOwners) + 1;
}

// ---- the mock's session ------------------------------------------------------------------------

function sessionUser(): MockUser | null {
  const id = Number(sessionStorage.getItem(SESSION_KEY));
  return users.find((user) => user.id === id) ?? null;
}

function setSession(user: MockUser | null): void {
  if (user) sessionStorage.setItem(SESSION_KEY, String(user.id));
  else sessionStorage.removeItem(SESSION_KEY);
}

function restoreSession(value: string | null): void {
  if (value === null) sessionStorage.removeItem(SESSION_KEY);
  else sessionStorage.setItem(SESSION_KEY, value);
}

export function expireSession(): void {
  setSession(null);
}

export function switchUser(username: string): void {
  const user = users.find((candidate) => candidate.username === username);
  if (!user) throw new Error(`No mock user ${username}`);
  setSession(user);
}

// ---- responses ---------------------------------------------------------------------------------

const HEADERS = { "Content-Type": "application/json", "X-Mock": MOCK_MARKER };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: HEADERS });
}

function error(
  status: number,
  code: string,
  message: string,
  fields?: Record<string, string>,
): Response {
  return json(status, { error: { code, message, ...(fields ? { fields } : {}) } } satisfies ErrorBody);
}

function gatewayTimeout(): Response {
  const page = "<html><head><title>504 Gateway Time-out</title></head><body>504 Gateway Time-out</body></html>";
  return new Response(page, { status: 504, headers: { "Content-Type": "text/html", "X-Mock": MOCK_MARKER } });
}

function noContent(): Response {
  return new Response(null, { status: 204, headers: { "X-Mock": MOCK_MARKER } });
}

function readCredentials(init: RequestInit): { username: string; password: string } {
  try {
    const body = JSON.parse(String(init.body ?? "{}")) as Record<string, unknown>;
    return { username: String(body.username ?? ""), password: String(body.password ?? "") };
  } catch {
    return { username: "", password: "" };
  }
}

function readBody(init: RequestInit): Record<string, unknown> {
  try {
    return JSON.parse(String(init.body ?? "{}")) as Record<string, unknown>;
  } catch {
    return {};
  }
}

// ---- the mock's records (sessionStorage, like the session) -------------------------------------
// Small on purpose: a duplicate (same course and term) gets 409, everything else is accepted.
// Other error states come from failNext.

const RECORD_KEY = "cc-mock-record";

interface StoredEntry extends RecordEntryIn {
  id: number;
}

interface RecordStore {
  nextId: number;
  byUser: Record<string, StoredEntry[]>;
}

function loadRecords(): RecordStore {
  const saved = sessionStorage.getItem(RECORD_KEY);
  if (saved) return JSON.parse(saved) as RecordStore;
  let nextId = 1;
  const byUser: Record<string, StoredEntry[]> = {};
  for (const [userId, entries] of Object.entries(MOCK_RECORDS)) {
    byUser[userId] = entries.map((entry) => ({ ...entry, id: nextId++ }));
  }
  return { nextId, byUser };
}

function saveRecords(store: RecordStore): void {
  sessionStorage.setItem(RECORD_KEY, JSON.stringify(store));
}

function toEntry(stored: StoredEntry): RecordEntry {
  const course = MOCK_COURSES.find((c) => c.course_id === stored.course_id);
  return {
    ...stored,
    grade: stored.grade ?? null,
    code: course?.code ?? stored.course_id,
    title: course?.title ?? "",
    term_name: formatTerm(stored.term),
  };
}

function recordList(entries: StoredEntry[]): RecordList {
  const sorted = [...entries].sort((a, b) => (a.term === b.term ? a.id - b.id : a.term < b.term ? -1 : 1));
  const sum = (status: string) =>
    Math.round(entries.filter((e) => e.status === status).reduce((t, e) => t + e.credits, 0) * 10) / 10;
  return {
    entries: sorted.map(toEntry),
    credits_entered: { completed: sum("completed"), in_progress: sum("in_progress") },
  };
}

function entryIn(body: Record<string, unknown>): RecordEntryIn {
  return {
    course_id: String(body.course_id),
    term: String(body.term),
    status: body.status === "in_progress" ? "in_progress" : "completed",
    grade: (body.grade ?? null) as RecordEntryIn["grade"],
    credits: Number(body.credits),
    at_uw: body.at_uw !== false,
  };
}

// ---- the advisor (Step 4 → Mocks) -----------------------------------------------------------------

let nextAdvisorVariant: AdvisorVariant | null = null;
let nextRunId = 1;

/** The next POST /api/advisor/ask answers with this variant (one use). Default: unavailable. */
export function advisorNext(variant: AdvisorVariant): void {
  nextAdvisorVariant = variant;
}

const DUPLICATE = "That course is already on your record for that term.";

/** Step 3b → Mocks: mock-cert's eligibility follows the user's declarations at request time. */
function answerAudit(user: MockUser, slug: string): Response {
  if (slug === MOCK_MAJOR_AUDIT.slug) return json(200, MOCK_MAJOR_AUDIT);
  if (slug === MOCK_CERT_AUDIT.slug) {
    const excluded = user.declared_programs.filter((name) => name === MOCK_CERT_NOT_WITH);
    return json(200, { ...MOCK_CERT_AUDIT, eligible: excluded.length === 0, ineligible_because: excluded });
  }
  return error(404, "not_found", "Not found.");
}

/** Record, courses and profile routes: signed-in students only. */
function answerPrivate(user: MockUser, method: string, path: string, init: RequestInit): Response {
  if (path === "/api/program-names" && method === "GET") return json(200, MOCK_PROGRAM_NAMES);
  if (path === "/api/programs" && method === "GET") return json(200, MOCK_PROGRAMS);
  if (path === "/api/advisor/ask" && method === "POST") {
    const variant = nextAdvisorVariant ?? "unavailable"; // like MODEL_PROVIDER=mock with no script
    nextAdvisorVariant = null;
    return json(200, mockAdvisorAnswer(variant, nextRunId++));
  }
  const auditMatch = /^\/api\/audit\/([^/]+)$/.exec(path);
  if (auditMatch && method === "GET") return answerAudit(user, decodeURIComponent(auditMatch[1]));
  const courseMatch = /^\/api\/courses\/([^/]+)$/.exec(path);
  if (courseMatch && method === "GET") {
    const id = decodeURIComponent(courseMatch[1]);
    const course = MOCK_COURSES.find((c) => c.course_id === id);
    return course ? json(200, courseDetail(course)) : error(404, "not_found", "Not found.");
  }
  if (path === "/api/me/declared-programs" && method === "PUT") {
    const names = readBody(init).names;
    const list = Array.isArray(names) ? names.map(String) : [];
    if (list.length > 3) {
      return error(422, "validation_error", "Some fields are not valid.", {
        names: "Choose at most 3 programs.",
      });
    }
    user.declared_programs = list;
    saveUsers();
    return json(200, toMe(user));
  }

  const store = loadRecords();
  const mine = (store.byUser[user.id] ??= []);
  const clash = (entry: RecordEntryIn, exceptId: number | null) =>
    mine.some((e) => e.course_id === entry.course_id && e.term === entry.term && e.id !== exceptId);

  if (path === "/api/record" && method === "GET") return json(200, recordList(mine));
  if (path === "/api/record" && method === "POST") {
    const entry = entryIn(readBody(init));
    if (clash(entry, null)) return error(409, "conflict", DUPLICATE);
    const stored = { ...entry, id: store.nextId++ };
    mine.push(stored);
    saveRecords(store);
    return json(201, toEntry(stored));
  }
  const entryMatch = /^\/api\/record\/(\d+)$/.exec(path);
  if (entryMatch) {
    const index = mine.findIndex((e) => e.id === Number(entryMatch[1]));
    if (index < 0) return error(404, "not_found", "Not found.");
    if (method === "DELETE") {
      mine.splice(index, 1);
      saveRecords(store);
      return noContent();
    }
    if (method === "PATCH") {
      const merged = { ...mine[index], ...entryIn({ ...mine[index], ...readBody(init) }) };
      if (clash(merged, merged.id)) return error(409, "conflict", DUPLICATE);
      mine[index] = merged;
      saveRecords(store);
      return json(200, toEntry(merged));
    }
  }
  return error(404, "not_found", `Not mocked yet: ${method} ${path}`);
}

function searchCourses(url: URL): Response {
  const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
  const limit = Number(url.searchParams.get("limit") ?? 10);
  const compact = (text: string) => text.toLowerCase().replace(/\s+/g, "");
  const hits = MOCK_COURSES.filter(
    (c) => compact(c.code).includes(compact(q)) || c.title.toLowerCase().includes(q),
  );
  return json(200, hits.slice(0, limit));
}

/** Answers a request as the mock's session is now. */
function answer(name: string, init: RequestInit, url: URL): Response {
  const [method, path] = name.split(" ");
  const isPrivate =
    path === "/api/program-names" ||
    path === "/api/programs" ||
    path.startsWith("/api/audit/") ||
    path === "/api/advisor/ask" ||
    path.startsWith("/api/courses/") ||
    path === "/api/me/declared-programs" ||
    path === "/api/record" ||
    path.startsWith("/api/record/");
  if (isPrivate) {
    const user = sessionUser();
    if (!user) return error(401, "not_signed_in", "Please sign in.");
    // The API's expected-user rule (API → Conventions): after the 401 check, before anything else.
    const expected = headerOf(init, "x-compass-user");
    if (expected !== null && expected !== String(user.id)) {
      return error(409, "user_mismatch", "You're signed in as a different account in another tab.");
    }
    if (path === "/api/courses/search" && method === "GET") return searchCourses(url);
    return answerPrivate(user, method, path, init);
  }
  switch (name) {
    case "POST /api/auth/signin": {
      const { username, password } = readCredentials(init);
      const user = users.find((u) => u.username === username && u.password === password);
      if (!user) return error(401, "wrong_credentials", "Wrong username or password.");
      setSession(user);
      return json(200, toMe(user));
    }
    case "POST /api/auth/signup": {
      const { username, password } = readCredentials(init);
      if (users.some((u) => u.username === username)) {
        return error(409, "username_taken", "That username is taken.");
      }
      const user: MockUser = {
        id: nextUserId(),
        username,
        role: "student",
        declared_programs: [],
        is_demo: false,
        password,
        note: `${MOCK_MARKER}: signed up in mock mode`,
      };
      users.push(user);
      saveUsers();
      setSession(user);
      return json(201, toMe(user));
    }
    case "POST /api/auth/signout":
      setSession(null);
      return noContent();
    case "GET /api/demo-accounts":
      return json(200, demoAccounts(users));
    case "GET /api/me": {
      const user = sessionUser();
      return user ? json(200, toMe(user)) : error(401, "not_signed_in", "Please sign in.");
    }
    default:
      return error(404, "not_found", `Not mocked yet: ${name}`);
  }
}

// ---- holding responses (for the session checks) ------------------------------------------------

const requested: string[] = []; // every request received, by name, oldest first
const headersByName = new Map<string, Record<string, string>>(); // the latest request's, per name

export function requests(): string[] {
  return [...requested];
}

/** The request headers of the latest request with this name, names lower-cased. */
export function lastHeaders(name: string): Record<string, string> | null {
  const headers = headersByName.get(name);
  return headers ? { ...headers } : null;
}

function headersOf(init: RequestInit): Record<string, string> {
  const out: Record<string, string> = {};
  new Headers(init.headers).forEach((value, key) => (out[key] = value));
  return out;
}

function headerOf(init: RequestInit, name: string): string | null {
  return new Headers(init.headers).get(name);
}

const holds: string[] = []; // names whose next request is held
const held: { name: string; deliver: () => void }[] = [];

export function hold(name: string): void {
  holds.push(name);
}

/** With a name: the oldest held response for it. Without: every held response, oldest first. */
export function release(name?: string): void {
  if (name === undefined) {
    held.splice(0).forEach((entry) => entry.deliver());
    return;
  }
  const index = held.findIndex((entry) => entry.name === name);
  if (index >= 0) held.splice(index, 1)[0].deliver();
}

// ---- forced failures (for the step 2 checks) ---------------------------------------------------

export type Failure =
  | "network"
  | "gateway" // a 504 with an HTML body, as Nginx sends after its 75 s proxy timeout
  | { status: number; code: string; message: string; fields?: Record<string, string> };

const failures: { name: string; failure: Failure }[] = [];

/** The next matching request fails this way instead of being answered, and changes nothing. */
export function failNext(name: string, failure: Failure): void {
  failures.push({ name, failure });
}

function takeFailure(name: string): Failure | null {
  const index = failures.findIndex((entry) => entry.name === name);
  return index >= 0 ? failures.splice(index, 1)[0].failure : null;
}

// ---- the transport -----------------------------------------------------------------------------

function abortError(): DOMException {
  return new DOMException("The request was aborted.", "AbortError");
}

export const mockTransport: Transport = (path, init) => {
  const url = new URL(path, window.location.origin);
  const name = `${(init.method ?? "GET").toUpperCase()} ${url.pathname}`;
  const signal = init.signal ?? undefined;
  requested.push(name);
  headersByName.set(name, headersOf(init));

  const failure = takeFailure(name);
  if (failure !== null) {
    return new Promise((resolve, reject) =>
      setTimeout(() => {
        if (failure === "network") reject(new TypeError("Failed to fetch (mock)"));
        else if (failure === "gateway") resolve(gatewayTimeout());
        else resolve(error(failure.status, failure.code, failure.message, failure.fields));
      }, LATENCY_MS),
    );
  }

  const holdIndex = holds.indexOf(name);
  if (holdIndex >= 0) {
    holds.splice(holdIndex, 1);
    // Answered now, delivered on release. Its session change (sign-in, sign-out) waits for the
    // release too, as a real cookie does. A held response ignores abort, like one already on
    // its way.
    const before = sessionStorage.getItem(SESSION_KEY);
    const response = answer(name, init, url);
    const after = sessionStorage.getItem(SESSION_KEY);
    restoreSession(before);
    return new Promise((resolve) =>
      held.push({
        name,
        deliver: () => {
          if (after !== before) restoreSession(after);
          resolve(response);
        },
      }),
    );
  }

  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve(answer(name, init, url));
    }, LATENCY_MS);
    function onAbort() {
      clearTimeout(timer);
      reject(abortError());
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
};
