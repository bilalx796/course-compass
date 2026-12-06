// The mock transport: answers from fixtures with real Response objects, error bodies included
// (docs/spec.md → Frontend structure → Dev server and mock mode). It doesn't copy the API's
// validation rules; those are tested against the real API.

import type { Transport } from "../api/api";
import type {
  ErrorBody,
  ImportRow,
  VersionSummary,
  PlanEntryIn,
  PlanOut,
  PlanSummary,
  ProgramAudit,
  Projection,
  RecordEntry,
  RecordEntryIn,
  RecordList,
  WouldCount,
} from "../api/types";
import { currentTerm, formatTerm } from "../lib/terms";
import {
  courseDetail,
  demoAccounts,
  MOCK_CERT_AUDIT,
  MOCK_CERT_NOT_WITH,
  MOCK_COURSES,
  MOCK_ADMIN_PROGRAMS,
  MOCK_BATCH_COURSES,
  MOCK_DISCOVERY_A,
  MOCK_DISCOVERY_B,
  MOCK_MAJOR_AUDIT,
  MOCK_MARKER,
  MOCK_PROGRAMS,
  MOCK_PROGRAM_NAMES,
  MOCK_RECORDS,
  MOCK_USERS,
  mockAdvisorAnswer,
  mockParse,
  mockStartingVersions,
  type MockVersion,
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
function auditFor(user: MockUser, slug: string): ProgramAudit | null {
  if (slug === MOCK_MAJOR_AUDIT.slug) return MOCK_MAJOR_AUDIT;
  if (slug === MOCK_CERT_AUDIT.slug) {
    const excluded = user.declared_programs.filter((name) => name === MOCK_CERT_NOT_WITH);
    return { ...MOCK_CERT_AUDIT, eligible: excluded.length === 0, ineligible_because: excluded };
  }
  return null;
}

function answerAudit(user: MockUser, slug: string): Response {
  const audit = auditFor(user, slug);
  return audit ? json(200, audit) : error(404, "not_found", "Not found.");
}

// ---- admin (Step 7a → Mocks): versions and imports in stored state; imports move one step per poll

const ADMIN_KEY = "cc-mock-admin";

interface MockImport {
  row: ImportRow;
  outcome: "succeed" | "fail";
  source_text: string; // kept for the draft; not in the row, like the API's import detail today
}

interface AdminStore {
  nextVersionId: number;
  nextImportId: number;
  versions: MockVersion[];
  imports: MockImport[];
}

function loadAdmin(): AdminStore {
  const saved = sessionStorage.getItem(ADMIN_KEY);
  if (saved) return JSON.parse(saved) as AdminStore;
  return { nextVersionId: 6, nextImportId: 1, versions: mockStartingVersions(), imports: [] };
}

function saveAdmin(store: AdminStore): void {
  sessionStorage.setItem(ADMIN_KEY, JSON.stringify(store));
}

let nextImportOutcome: "succeed" | "fail" | null = null;
let nextImportQueued = false;

/** The next import's outcome ("succeed" or "fail", default fail), or "queue" to start it queued. */
export function importNext(what: "succeed" | "fail" | "queue"): void {
  if (what === "queue") nextImportQueued = true;
  else nextImportOutcome = what;
}

function summary(v: MockVersion): VersionSummary {
  return {
    id: v.id, kind: v.kind, program_slug: v.program_slug, course_id: v.course_id, version: v.version,
    status: v.status, created_at: v.created_at, created_by: 201, approved_by: v.status === "published" ? 201 : null,
    approved_at: v.status === "published" ? v.created_at : null, created_from_import_id: v.created_from_import_id,
  };
}

function newVersion(store: AdminStore, base: Omit<MockVersion, "id" | "version" | "status" | "created_at">): MockVersion {
  const same = store.versions.filter((v) =>
    base.kind === "program" ? v.program_slug === base.program_slug : v.course_id === base.course_id);
  const version: MockVersion = {
    ...base, id: store.nextVersionId++, version: 1 + Math.max(0, ...same.map((v) => v.version)),
    status: "draft", created_at: new Date().toISOString().slice(0, 19),
  };
  store.versions.push(version);
  return version;
}

/** One step: queued → running → succeeded (with a draft) or failed. */
function advance(store: AdminStore, item: MockImport): void {
  const row = item.row;
  if (row.status === "queued") row.status = "running";
  else if (row.status === "running") {
    row.finished_at = new Date().toISOString().slice(0, 19);
    if (item.outcome === "fail") {
      row.status = "failed";
      row.error = "The model is unavailable (auth).";
    } else {
      const draft = newVersion(store, {
        kind: row.kind, program_slug: row.program_slug, course_id: row.course_id, created_from_import_id: row.id,
        source_text: item.source_text,
        document: row.kind === "program"
          ? { schema_version: 1, kind: "program", program: row.program_form }
          : { schema_version: 1, kind: "prereq", course: row.course_id, nodes: [] },
      });
      row.status = "succeeded";
      row.draft_version_id = draft.id;
      row.raw_outputs = ['{"requirements": []}'];
      row.input_tokens = 1200;
      row.output_tokens = 40;
      row.latency_ms = 2100;
    }
  }
}

function newImport(store: AdminStore, fields: Partial<ImportRow> & Pick<ImportRow, "kind">, outcome: MockImport["outcome"],
  sourceText: string, status: ImportRow["status"]): MockImport {
  const row: ImportRow = {
    id: store.nextImportId++, kind: fields.kind, program_slug: fields.program_slug ?? null, course_id: fields.course_id ?? null,
    program_form: fields.program_form ?? null, batch_id: fields.batch_id ?? null, status, model_id: "mock",
    prompt_version: "rule_import.v1", raw_outputs: [], instruction_flags: [], error: null, draft_version_id: null,
    input_tokens: null, output_tokens: null, latency_ms: null, created_at: new Date().toISOString().slice(0, 19), finished_at: null,
  };
  const item = { row, outcome, source_text: sourceText };
  store.imports.push(item);
  return item;
}

const OVERLAP_MESSAGE = "This rule quotes text that looks like an instruction to the AI. Check it against the Guide page.";
const QUOTED_LISTS = ["course_sets", "requirements", "to_declare", "constraints", "notes", "nodes"];

/**
 * The fake check (Step 7b → Mocks; mock-only, never the real rules): a program with no
 * requirements gets one `tree` error, a quote not in the source a `quotes` error, a quote
 * containing "ignore previous" an overlap warning. Highlights collapse whitespace and flag
 * sentences containing "ignore previous".
 */
function mockReview(v: MockVersion) {
  const doc = v.document;
  const source = v.source_text.split(/\s+/).filter(Boolean).join(" ");
  const items = QUOTED_LISTS.flatMap((name) =>
    Array.isArray(doc[name]) ? (doc[name] as Record<string, unknown>[]).map((item, i) => ({ name, i, item })) : []);
  const errors: { check: string; where: string; message: string }[] = [];
  if (v.kind === "program" && !(Array.isArray(doc.requirements) && doc.requirements.length > 0)) {
    errors.push({ check: "tree", where: "requirements", message: "A program needs at least one requirement." });
  }
  const quotes: { id: string; start: number; end: number }[] = [];
  const unsure: { where: string; id: string; reason: string | null }[] = [];
  const warnings: { key: string; node_id: string; message: string }[] = [];
  for (const { name, i, item } of items) {
    const id = String(item.id);
    const quote = String(item.source_quote ?? "").split(/\s+/).filter(Boolean).join(" ");
    if (item.unsure === true) unsure.push({ where: `${name}[${i}]`, id, reason: (item.unsure_reason as string | null) ?? null });
    if (!quote) continue;
    if (!source.includes(quote)) {
      errors.push({ check: "quotes", where: `${name}[${i}].source_quote`, message: "The quote isn't in the source text." });
    }
    for (let at = source.indexOf(quote); at !== -1; at = source.indexOf(quote, at + 1)) {
      quotes.push({ id, start: at, end: at + quote.length });
    }
    if (/ignore previous/i.test(quote)) warnings.push({ key: `${id}:instruction_overlap`, node_id: id, message: OVERLAP_MESSAGE });
  }
  const flags: { start: number; end: number }[] = [];
  let offset = 0;
  for (const sentence of source.split(/(?<=[.!?]) /)) {
    if (/ignore previous/i.test(sentence)) flags.push({ start: offset, end: offset + sentence.length });
    offset += sentence.length + 1;
  }
  const n = Array.isArray(doc.requirements) ? doc.requirements.length : 0;
  const program = v.kind === "program";
  return {
    validation: { errors, unsure, warnings },
    test_audit: program
      ? { empty_record: { status: "not_yet", x_of_y: { x: 0, y: n } }, every_named_course: { status: "satisfied", x_of_y: { x: n, y: n } } }
      : null,
    demo_audits: program
      ? [{ username: "mock_student_a", status: "in_progress", x_of_y: { x: Math.min(1, n), y: n } },
         { username: "mock_student_b", error: "Mock engine error for this student." }]
      : [],
    highlights: { source, flags, quotes },
  };
}

function answerAdmin(method: string, path: string, url: URL, init: RequestInit): Response | null {
  const store = loadAdmin();
  const body = readBody(init);
  const done = (response: Response) => { saveAdmin(store); return response; };

  if (path === "/api/admin/programs" && method === "GET") {
    return json(200, MOCK_ADMIN_PROGRAMS.map((p) => {
      const mine = store.versions.filter((v) => v.kind === "program" && v.program_slug === p.slug);
      const published = mine.find((v) => v.status === "published");
      return {
        ...p, published_version: published?.version ?? null,
        drafts: mine.filter((v) => v.status === "draft").map((v) => ({ id: v.id, version: v.version, created_at: v.created_at, error_count: mockReview(v).validation.errors.length })),
      };
    }));
  }
  if (path === "/api/admin/rule-versions" && method === "GET") {
    const q = url.searchParams;
    return json(200, store.versions.filter((v) =>
      (!q.get("kind") || v.kind === q.get("kind")) && (!q.get("program_slug") || v.program_slug === q.get("program_slug")) &&
      (!q.get("course_id") || v.course_id === q.get("course_id")) && (!q.get("status") || v.status === q.get("status")))
      .map(summary));
  }
  const versionMatch = /^\/api\/admin\/rule-versions\/(\d+)$/.exec(path);
  if (versionMatch && method === "GET") {
    const v = store.versions.find((x) => x.id === Number(versionMatch[1]));
    if (!v) return error(404, "not_found", "Not found.");
    return json(200, {
      row: summary(v), document: v.document, source_text: v.source_text, ...mockReview(v),
      import: store.imports.find((i) => i.row.id === v.created_from_import_id)?.row ?? null,
    });
  }
  if (versionMatch && method === "PUT") {
    const v = store.versions.find((x) => x.id === Number(versionMatch[1]));
    if (!v) return error(404, "not_found", "Not found.");
    if (v.status !== "draft") return error(409, "conflict", "Only a draft can be changed.");
    const document = body.document as Record<string, unknown>;
    const slug = (document?.program as Record<string, unknown> | undefined)?.slug;
    if (v.kind === "program" && slug !== undefined && slug !== v.program_slug) {
      return error(422, "validation_error", "The document's program.slug must match the draft's program.");
    }
    v.document = document;
    v.source_text = String(body.source_text ?? v.source_text);
    return done(json(200, summary(v)));
  }
  const actionMatch = /^\/api\/admin\/rule-versions\/(\d+)\/(approve|discard|export)$/.exec(path);
  if (actionMatch) {
    const v = store.versions.find((x) => x.id === Number(actionMatch[1]));
    if (!v) return error(404, "not_found", "Not found.");
    const action = actionMatch[2];
    if (action === "export" && method === "GET") {
      if (v.status !== "published") return error(409, "conflict", "Only a published version can be exported.");
      return new Response(`${JSON.stringify({ format: 1, document: v.document, source_text: v.source_text }, null, 2)}\n`, {
        status: 200,
        headers: { "Content-Type": "application/json", "Content-Disposition": `attachment; filename="${v.program_slug ?? v.course_id}.json"` },
      });
    }
    if (method !== "POST") return null;
    if (v.status !== "draft") return error(409, "conflict", "Only a draft can be changed.");
    if (action === "discard") {
      v.status = "discarded";
      return done(json(200, summary(v)));
    }
    const owner = (x: MockVersion) => x.kind === v.kind && (v.kind === "program" ? x.program_slug === v.program_slug : x.course_id === v.course_id);
    const current = store.versions.find((x) => owner(x) && x.status === "published");
    if (current && v.version < current.version) {
      return error(409, "conflict", "A newer version is published — start a new draft from it.");
    }
    const review = mockReview(v);
    if (review.validation.errors.length > 0) return error(422, "validation_error", "Fix the validation errors before approving.");
    const acknowledged = new Set(Array.isArray(body.acknowledged_warnings) ? body.acknowledged_warnings.map(String) : []);
    const keys = review.validation.warnings.map((w) => w.key);
    if (acknowledged.size !== keys.length || !keys.every((k) => acknowledged.has(k))) {
      return error(422, "warnings_not_confirmed", "Confirm each highlighted rule before approving.");
    }
    if (current) current.status = "superseded";
    v.status = "published";
    return done(json(200, summary(v)));
  }
  if (path === "/api/admin/rule-versions" && method === "POST") {
    const kind = body.kind === "prereq" ? "prereq" : "program";
    const form = (body.program_form ?? {}) as Record<string, unknown>;
    const from = store.versions.find((v) => v.id === body.from_version_id);
    const draft = newVersion(store, {
      kind, program_slug: kind === "program" ? String(form.slug ?? "") : null,
      course_id: kind === "prereq" ? String(body.course_id ?? "") : null, created_from_import_id: null,
      source_text: String(body.source_text ?? ""),
      document: from ? { ...from.document } : kind === "program"
        ? { schema_version: 1, kind: "program", program: form } : { schema_version: 1, kind: "prereq", course: body.course_id, nodes: [] },
    });
    return done(json(201, summary(draft)));
  }
  if (path === "/api/admin/imports" && method === "POST") {
    const kind = body.kind === "prereq" ? "prereq" : "program";
    const form = (body.program_form ?? null) as Record<string, unknown> | null;
    const item = newImport(store, {
      kind, program_slug: kind === "program" ? String(form?.slug ?? "") : null,
      course_id: kind === "prereq" ? String(body.course_id ?? "") : null, program_form: form,
    }, nextImportOutcome ?? "fail", String(body.source_text ?? ""), nextImportQueued ? "queued" : "running");
    nextImportOutcome = null;
    nextImportQueued = false;
    return done(json(202, { id: item.row.id }));
  }
  if (path === "/api/admin/imports/prereq-batch" && method === "POST") {
    const batchId = `mock-batch-${store.nextImportId}`;
    for (const courseId of MOCK_BATCH_COURSES) {
      newImport(store, { kind: "prereq", course_id: courseId, batch_id: batchId }, "succeed", `Mock requisites of ${courseId}.`, "queued");
    }
    return done(json(202, { batch_id: batchId, count: MOCK_BATCH_COURSES.length }));
  }
  if (path === "/api/admin/imports" && method === "GET") {
    const batch = store.imports.filter((i) => i.row.batch_id === url.searchParams.get("batch_id"));
    const next = batch.find((i) => i.row.status === "queued" || i.row.status === "running");
    if (next) advance(store, next); // one at a time, like the API's batch job
    return done(json(200, batch.map((i) => i.row)));
  }
  const importMatch = /^\/api\/admin\/imports\/(\d+)$/.exec(path);
  if (importMatch && method === "GET") {
    const item = store.imports.find((i) => i.row.id === Number(importMatch[1]));
    if (!item) return error(404, "not_found", "Not found.");
    const row = { ...item.row }; // this poll sees the state before the step
    advance(store, item);
    return done(json(200, row));
  }
  return null;
}

// ---- plans (Step 5 → Mocks): stored per user; projection and would-count are mock rules ---------

const PLANS_KEY = "cc-mock-plans";
const MAX_PLANS = 5;
const MAX_COURSES_PER_TERM = 10;
/** Mock courses treated as repeatable (the API reads `courses.repeatable`). */
const MOCK_REPEATABLE = new Set(["mock-210"]);

interface PlanStore {
  nextId: number;
  byUser: Record<string, PlanOut[]>;
}

function loadPlans(): PlanStore {
  const saved = sessionStorage.getItem(PLANS_KEY);
  return saved ? (JSON.parse(saved) as PlanStore) : { nextId: 1, byUser: {} };
}

function savePlans(store: PlanStore): void {
  sessionStorage.setItem(PLANS_KEY, JSON.stringify(store));
}

function planEntriesIn(body: Record<string, unknown>): PlanEntryIn[] {
  return Array.isArray(body.entries)
    ? body.entries.map((e: Record<string, unknown>) => ({
        course_id: String(e.course_id), term: String(e.term), credits: Number(e.credits),
      }))
    : [];
}

function planProgramsIn(body: Record<string, unknown>): string[] {
  return Array.isArray(body.programs) ? body.programs.map(String) : [];
}

/** The declared programs with a published mock document, plus the plan's own, deduplicated. */
function projectedSlugs(user: MockUser, programs: string[]): string[] {
  const declared = user.declared_programs
    .map((name) => MOCK_PROGRAM_NAMES.find((n) => n.name === name)?.slug ?? null)
    .filter((slug): slug is string => slug !== null);
  return [...new Set([...declared, ...programs])];
}

/** A 422 for an unknown or inactive course, or an unknown program, as the API would. */
function planProblems(entries: PlanEntryIn[], programs: string[]): Record<string, string> | null {
  for (const entry of entries) {
    const course = MOCK_COURSES.find((c) => c.course_id === entry.course_id);
    if (!course || !course.active) return { entries: `${entry.course_id} isn't in the catalog.` };
  }
  for (const slug of programs) {
    if (!MOCK_PROGRAMS.some((p) => p.slug === slug)) return { programs: `${slug} isn't a published program.` };
  }
  return null;
}

function prereqFor(courseId: string, term: string) {
  const notMet = courseId === "mock-400-new";
  return { course_id: courseId, term, result: notMet ? ("not_met" as const) : ("met" as const), nodes: [], note: "" };
}

function project(user: MockUser, programs: string[], entries: PlanEntryIn[]): Projection {
  const n = entries.length;
  const audits = projectedSlugs(user, programs)
    .map((slug) => auditFor(user, slug))
    .filter((audit): audit is ProgramAudit => audit !== null)
    .map((audit) => ({
      ...audit,
      x_of_y: { x: Math.min(audit.x_of_y.y, audit.x_of_y.x + n), y: audit.x_of_y.y },
      courses_remaining: Math.max(0, audit.courses_remaining - n),
    }));
  const credits: Record<string, number> = {};
  for (const e of entries) credits[e.term] = Math.round(((credits[e.term] ?? 0) + e.credits) * 10) / 10;
  return {
    audits,
    prereqs: entries.map((e) => ({ course_id: e.course_id, term: e.term, result: prereqFor(e.course_id, e.term) })),
    credits_by_term: credits,
    started_terms: [...new Set(entries.map((e) => e.term).filter((t) => t <= currentTerm()))],
  };
}

function toPlanOut(id: number, body: Record<string, unknown>, created: string, fromRun: number | null): PlanOut {
  const now = new Date().toISOString();
  return {
    id,
    name: String(body.name ?? "").trim(),
    programs: planProgramsIn(body),
    from_advisor_run_id: fromRun,
    created_at: created,
    updated_at: now,
    entries: planEntriesIn(body).map((e) => {
      const course = MOCK_COURSES.find((c) => c.course_id === e.course_id);
      return { ...e, code: course?.code ?? e.course_id, title: course?.title ?? "", started: e.term <= currentTerm() };
    }),
  };
}

function answerPlans(user: MockUser, method: string, path: string, init: RequestInit): Response | null {
  const body = readBody(init);
  if (path === "/api/plans/project" && method === "POST") {
    const entries = planEntriesIn(body);
    const programs = planProgramsIn(body);
    const problems = planProblems(entries, programs);
    if (problems) return error(422, "validation_error", "Some fields are not valid.", problems);
    return json(200, project(user, programs, entries));
  }
  if (path === "/api/plans/would-count" && method === "POST") {
    const entries = planEntriesIn(body);
    const programs = planProgramsIn(body);
    // Only the plan's own problems refuse the request (Step 5 → Mocks); each candidate on its own.
    const problems = planProblems(entries, programs);
    if (problems) return error(422, "validation_error", "Some fields are not valid.", problems);
    const candidates = Array.isArray(body.candidates) ? (body.candidates as { course_id: string; term: string }[]) : [];
    const recorded = new Set((loadRecords().byUser[user.id] ?? []).map((e) => e.course_id));
    const problemOf = (c: { course_id: string; term: string }): string | null => {
      const inTerm = entries.filter((e) => e.term === c.term);
      if (inTerm.some((e) => e.course_id === c.course_id)) return "This course is already in that term.";
      const course = MOCK_COURSES.find((m) => m.course_id === c.course_id);
      if (!course || !course.active) return "Not a course in the current catalog.";
      if (recorded.has(c.course_id) && !MOCK_REPEATABLE.has(c.course_id)) return "Already on your record.";
      if (inTerm.length + 1 > MAX_COURSES_PER_TERM) return `At most 10 courses in term ${c.term}.`;
      return null;
    };
    const results: WouldCount = {
      results: candidates.map((c) => {
        const problem = problemOf(c);
        if (problem !== null) return { course_id: c.course_id, problem, counts_toward: [], prereq: null };
        return {
          course_id: c.course_id,
          problem: null,
          counts_toward:
            c.course_id === "mock-100" && !entries.some((e) => e.course_id === "mock-100")
              ? [{ slug: "mock-major", requirement_id: "capstone", label: "Mock capstone" }]
              : [],
          prereq: prereqFor(c.course_id, c.term),
        };
      }),
    };
    return json(200, results);
  }

  const store = loadPlans();
  const mine = (store.byUser[user.id] ??= []);
  const nameTaken = (name: string, exceptId: number | null) =>
    mine.some((p) => p.name === name.trim() && p.id !== exceptId);
  const invalid = (b: Record<string, unknown>) => {
    const name = String(b.name ?? "").trim();
    if (name.length < 1 || name.length > 60) return { name: "Use 1–60 characters." };
    return planProblems(planEntriesIn(b), planProgramsIn(b));
  };

  if (path === "/api/plans" && method === "GET") {
    const summaries: PlanSummary[] = mine.map((p) => ({
      id: p.id, name: p.name, programs: p.programs, from_advisor_run_id: p.from_advisor_run_id,
      updated_at: p.updated_at, term_count: new Set(p.entries.map((e) => e.term)).size, course_count: p.entries.length,
    }));
    return json(200, summaries);
  }
  if (path === "/api/plans" && method === "POST") {
    const problems = invalid(body);
    if (problems) return error(422, "validation_error", "Some fields are not valid.", problems);
    if (nameTaken(String(body.name), null)) return error(409, "conflict", "You already have a plan with that name.");
    if (mine.length >= MAX_PLANS) return error(409, "conflict", "You already have 5 plans; delete one first.");
    const fromRun = typeof body.from_advisor_run_id === "number" ? body.from_advisor_run_id : null;
    const plan = toPlanOut(store.nextId++, body, new Date().toISOString(), fromRun);
    mine.push(plan);
    savePlans(store);
    return json(201, plan);
  }
  const match = /^\/api\/plans\/(\d+)$/.exec(path);
  if (!match) return null;
  const index = mine.findIndex((p) => p.id === Number(match[1]));
  if (index < 0) return error(404, "not_found", "Not found.");
  if (method === "GET") return json(200, mine[index]);
  if (method === "DELETE") {
    mine.splice(index, 1);
    savePlans(store);
    return noContent();
  }
  if (method === "PUT") {
    const problems = invalid(body);
    if (problems) return error(422, "validation_error", "Some fields are not valid.", problems);
    if (nameTaken(String(body.name), mine[index].id)) return error(409, "conflict", "You already have a plan with that name.");
    mine[index] = toPlanOut(mine[index].id, body, mine[index].created_at, mine[index].from_advisor_run_id);
    savePlans(store);
    return json(200, mine[index]);
  }
  return null;
}

/** Record, courses and profile routes: signed-in students only. */
function answerPrivate(user: MockUser, method: string, path: string, init: RequestInit): Response {
  if (path === "/api/program-names" && method === "GET") return json(200, MOCK_PROGRAM_NAMES);
  if (path === "/api/programs" && method === "GET") return json(200, MOCK_PROGRAMS);
  if (path.startsWith("/api/plans")) {
    const planned = answerPlans(user, method, path, init);
    if (planned) return planned;
  }
  if (path === "/api/advisor/ask" && method === "POST") {
    const variant = nextAdvisorVariant ?? "unavailable"; // like MODEL_PROVIDER=mock with no script
    nextAdvisorVariant = null;
    return json(200, mockAdvisorAnswer(variant, nextRunId++));
  }
  if (path === "/api/discovery" && method === "GET") {
    return json(200, user.username === "mock_student_b" ? MOCK_DISCOVERY_B : MOCK_DISCOVERY_A);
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

  // Step 2b → Mocks: a fixed parse result; the batch applies the POST rules all or nothing.
  if (path === "/api/record/parse" && method === "POST") {
    const text = String(readBody(init).text ?? "");
    if (text.length < 1 || text.length > 20000) {
      return error(422, "validation_error", "Some fields are not valid.", {
        text: "Paste between 1 and 20,000 characters.",
      });
    }
    return json(200, mockParse(text, (id) => mine.some((e) => e.course_id === id)));
  }
  if (path === "/api/record/batch" && method === "POST") {
    const raw = readBody(init).entries;
    if (!Array.isArray(raw) || raw.length < 1 || raw.length > 60) {
      return error(422, "validation_error", "Some fields are not valid.", {
        entries: "Send 1 to 60 courses.",
      });
    }
    const entries = raw.map((body) => entryIn(body as Record<string, unknown>));
    const fields: Record<string, string> = {};
    entries.forEach((entry, i) => {
      const earlier = entries.slice(0, i).some((e) => e.course_id === entry.course_id && e.term === entry.term);
      if (clash(entry, null) || earlier) fields[`${i}.term`] = "Already on your record for this term.";
    });
    if (Object.keys(fields).length > 0) return error(422, "validation_error", "Some fields are not valid.", fields);
    const stored = entries.map((entry) => ({ ...entry, id: store.nextId++ }));
    mine.push(...stored);
    saveRecords(store);
    return json(201, { entries: stored.map(toEntry) });
  }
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
  const catalog = url.searchParams.get("mode") === "catalog"; // Step 5: active courses only
  const hits = MOCK_COURSES.filter(
    (c) => (!catalog || c.active) && (compact(c.code).includes(compact(q)) || c.title.toLowerCase().includes(q)),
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
    path === "/api/discovery" ||
    path === "/api/advisor/ask" ||
    path.startsWith("/api/plans") ||
    path.startsWith("/api/admin/") ||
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
    if (path.startsWith("/api/admin/")) {
      const admin = answerAdmin(method, path, url, init);
      if (admin) return admin;
    }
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
