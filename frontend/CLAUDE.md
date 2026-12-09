# frontend/

React 18 + TypeScript 5 (Vite 5), React Router 6, TanStack Query 5. Node 22 (`.nvmrc`).
The design is `docs/spec.md` → Screens → **Frontend structure**; change the spec first, then the code.

## Commands

- `npm ci`, then `npm run dev` (against the API via the `/api` proxy) or `npm run dev:mock` (fixtures, no backend)
- `npx tsc --noEmit` (what CI runs; `tsconfig.json` must keep `include: ["src"]`)
- `npm run build` → `dist/` (type check, then `vite build`; Nginx builds this in Docker)
- `npm run gen:types`: `src/api/openapi.json` → `src/api/generated.ts` (CI fails if they differ). After
  an API change, re-export the snapshot first; where the export command lives is open with Bilal
  (spec → Types). Until then: from `backend/`, with its dependencies installed, `APP_ENV=dev python
  -c` writing `json.dumps(create_app(Settings.from_env(), startup=None).openapi(), indent=2,
  sort_keys=True) + "\n"` to `../frontend/src/api/openapi.json`

## Where things are

| Path | What |
|---|---|
| `src/api/` | `api.ts` (the one fetch wrapper, `ApiError`, the session generation check, the `X-Compass-User` header, `download` for the admin export file), `openapi.json` + `generated.ts` (the API snapshot and its generated types; never edit by hand), `types.ts` (the names the code uses, aliasing the generated schemas), one file per endpoint area |
| `src/auth/` | `session.ts` (generation, ending a session, query client, global 401 / `user_mismatch` handling, sign-out state), `signOut.ts` (the sign-out flow), `accountCheck.ts` + `AccountNotice` (the check after a 409 `user_mismatch`), `useMe`, `RequireRole`, `SessionBoundary` |
| `src/mocks/` | Mock mode only: transport, fixtures, `window.__mock` controls. Loaded by a dynamic import in `main.tsx`; never imported elsewhere |
| `src/layouts/`, `src/components/`, `src/pages/` | Layouts, shared pieces, one page per screen. Shared across screens (Restyle): `ConfirmDialog` (every delete, discard and leave-with-unsaved-edits question), `Icons` (inline SVG, no icon library), `Brand` (logo and name), `ThemeToggle` |
| `src/components/admin/` | Admin programs and imports (step 7a): `ProgramFormView` (the program form and Guide text), `BatchList` (a prerequisite batch, polled), `importInputs.ts` (what a failed import's *Retry* and *Write rules by hand* reuse: never empty or made-up text), `queries.ts` (polling every 2 s while queued or running; the published id through the version list). Rule review (step 7b): `ReviewParts` (checks with warning ticks, test audit, source, import details, all as sent), `highlight.ts` (cuts the API's normalized source at its flag and quote offsets; never re-normalizes) |
| `src/components/advisor/` | The advisor's answer as sent (`AnswerView`: plain-text sentences, sources, plan card, *Open in planner* hand-off), `SummaryCard` (the student's audit summary when the advisor has no answer: engine data only, mounted only when due) and `lastAnswer.ts` (the last question and answer in the session's cache, written only if the session generation hasn't changed) |
| `src/components/audit/` | Degree audit's pieces, reused by later screens: `StatusBadge` (the four engine statuses, shown as sent; `course` rows read *Done* in place of *Satisfied*, and show no badge in place of *Not Yet*), `RequirementTree` (rows in the order sent, indented by `parent`; the *Required* tag, the *Choose N* line, the unclear-rule reason and the bold code plus catalog title from `kind`, `n`, `unsure_reason`, `code` and `title`; no *Not Yet* on a pick-N choice; two columns for a group of more than 20 leaf rows; `collapsible` adds the open / close toggles, all open at first), `ProgramChoice` (picker and switcher, each with its own error and *Retry*; `SourceLink`, the header's *Source ↗* to the program's `source_url`, shown only for `https://` and not while the list is loading or failed), `flags.ts` (the text for each audit flag, shared by Audit and Explore), `AuditSummary` (the ineligible and summary lines, shared with the advisor's summary card), `queries.ts` (with `useDeclaredSlug`, the program bare `/audit` opens) |
| `src/components/planner/` | The planner: `draft.ts` (the plan being edited as plain data: hand-off start, default names, unsaved comparison, request bodies), `PlanEditor` (save, discard, delete, the leave prompt), `ImpactPanel`, `AddCourse` (catalog search and would-count; every result is a candidate, and one with a `problem` shows it in place of *Add*), `queries.ts` (the projection keyed by the plan's content) |
| `src/components/record/` | Academic Record's pieces: table, record form, course picker, declared programs; `fields.ts` + `TermField` (the term, credits and T-grade rules, shared by the record form and *Add several courses*), `PasteCourses` (step 2b: paste, preview rows, all-or-nothing batch; a 422 key `"<i>.<field>"` names the i-th **sent** row, not the i-th preview row), `queries.ts` (query keys, invalidation after writes), `saveDeclaredPrograms.ts` (session checks before sending and on success) |
| `src/routes.ts` | The route patterns per role (the router is built from them) and the remembered-page target check (`canSee`, `targetFor`) |
| `src/lib/` | Plain helpers with no React or API code; `terms.ts` (term codes, current term, the recent-terms list, upcoming terms), `offering.ts` (the typically-offered hint), `handoff.ts` (router-state hand-offs to the advisor and planner, including the advisor's draft `entries` and `from_advisor_run_id`, and their readers: the state is optional) |
| `src/styles/global.css` | Every color is a variable, set for day on `:root` and for night on `html[data-theme="dark"]` (spec → Restyle → Colors); nothing imported from `docs/mockups/` |
| `public/` | `brand/app-icon.svg` (the logo), `favicon.svg` and `favicon.ico` (the tab icon), copied unchanged from the team's logo set, and `theme.js` (sets the theme before the page draws; a plain script, not part of the bundle) |

## Rules that are easy to break

- Colors only through the variables in `global.css`, so night mode keeps working; a new text color
  pair must stay at 4.5:1 in both themes. Green is the accent (buttons, links, hover); *Satisfied*
  has its own variable (`--satisfied`), *Not Yet* uses `--red*`, and the *danger* button (every
  delete and discard) `--danger*`, light pink in both themes. Error text uses `--error`, never
  `--red` (`--red` is a text color for the *Not Yet* fill, not for the page background).
- No em dash in text the frontend writes itself (Restyle check 13); use commas, colons, full stops
  or brackets.
- Deleting, discarding and leaving with unsaved edits always ask through `ConfirmDialog` (focus on
  *Cancel*); never an inline Yes / No.

- Pasted course text never goes into the query or mutation cache: never pass it as `mutate(text)` (the cache keeps `variables`). `PasteCourses` reads the box's state in `mutationFn` and sets `gcTime: 0`.
- Never show a status or number the API didn't send; the audit engine decides, the UI only renders.
- A screen reading a hand-off (`lib/handoff.ts`) treats it as optional: missing or malformed state
  means the empty screen. The advisor pre-fills the question and never sends it on its own.
- On the rule review page the source text is read-only (editing it could make an invented quote
  pass), and highlights use only the API's `highlights` offsets. *Approve* stays disabled while the
  JSON has unsaved edits, while there are validation errors, or until every warning is ticked.
- Advisor text is shown as plain text only (never `dangerouslySetInnerHTML` or Markdown), and an
  ask is never retried automatically.
- In the planner only *Save* creates or updates a plan; the projection is keyed by the plan's
  content, so never show a projection fetched for another body.
- Every request goes through `api.ts`. Sign-in, sign-up and sign-out pass `outsideSession: true`.
- Sign out only through `auth/signOut.ts`: it hides the user before asking the server, and blocks
  `/api/me` until the server confirms. Calling `api/auth.ts`'s `signOut()` directly skips both.
- Sign in and sign up only through `signInWith()` in `auth/signOut.ts`: it keeps sign-in and
  sign-out from being in flight together (a late sign-out response would clear the new cookie).
  Two gaps the lock leaves, to check whenever a screen adds a sign-in, sign-up or sign-out control:
  - The *Sign out* button (`signOut()`) doesn't check the sign-in lock. That is safe only while
    *Sign out* never shows on a page with a sign-in or sign-up form. If a screen puts them
    together, add the check to `signOut()` first (spec first: Signed-in state → Sign-out).
  - A refused `signInWith()` returns silently, with no error. Every form that calls it must disable
    its submit button while `isSigningIn()` or a sign-out is `pending`, as `SignInPage` does.
- A `stale` `ApiError` is never shown, cached or retried. A `user_mismatch` is never shown by a page
  or form (the account notice does). Check `isHandledElsewhere(error)` before anything else.
- A new route: add its pattern to `routes.ts` (and its page to `router.tsx`), or the remembered-page
  check sends users home instead. A new anonymous endpoint the app calls in-session: add it to
  `NO_EXPECTED_USER` in `api.ts`.
- Nothing outside `src/mocks/` may import from it, or mock code reaches the production bundle.
  Check: the marker `cc-mock-fixture-only` is in a mock build and not in `dist/`.
- Fixtures use synthetic users only (`mock_student_a`, `mock_student_b`, `mock_admin`).
