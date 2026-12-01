# frontend/

React 18 + TypeScript 5 (Vite 5), React Router 6, TanStack Query 5. Node 22 (`.nvmrc`).
The design is `docs/spec.md` → Screens → **Frontend structure**; change the spec first, then the code.

## Commands

- `npm ci`, then `npm run dev` (against the API via the `/api` proxy) or `npm run dev:mock` (fixtures, no backend)
- `npx tsc --noEmit` (what CI runs; `tsconfig.json` must keep `include: ["src"]`)
- `npm run build` → `dist/` (type check, then `vite build`; Nginx builds this in Docker)

## Where things are

| Path | What |
|---|---|
| `src/api/` | `api.ts` (the one fetch wrapper, `ApiError`, the session generation check), `types.ts` (hand-written from the spec), one file per endpoint area |
| `src/auth/` | `session.ts` (generation, ending a session, query client, global 401 handling, sign-out state), `signOut.ts` (the sign-out flow), `useMe`, `RequireRole`, `SessionBoundary` |
| `src/mocks/` | Mock mode only: transport, fixtures, `window.__mock` controls. Loaded by a dynamic import in `main.tsx`; never imported elsewhere |
| `src/layouts/`, `src/components/`, `src/pages/` | Layouts, shared pieces, one page per screen (placeholders until their step) |
| `src/components/record/` | My record's pieces: table, record form, course picker, declared programs; `queries.ts` (query keys, invalidation after writes), `saveDeclaredPrograms.ts` (session checks before sending and on success) |
| `src/lib/` | Plain helpers with no React or API code; `terms.ts` (term codes, current term, the recent-terms list) |
| `src/styles/global.css` | Variables re-typed from the mock-ups; nothing imported from `docs/mockups/` |

## Rules that are easy to break

- Never show a status or number the API didn't send; the audit engine decides, the UI only renders.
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
- A `stale` `ApiError` is never shown, cached or retried. Check `code === "stale"` before anything else.
- Nothing outside `src/mocks/` may import from it, or mock code reaches the production bundle.
  Check: the marker `cc-mock-fixture-only` is in a mock build and not in `dist/`.
- Fixtures use synthetic users only (`mock_student_a`, `mock_student_b`, `mock_admin`).
