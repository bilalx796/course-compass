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
| `src/auth/` | `session.ts` (generation, ending a session, query client, global 401 handling), `useMe`, `RequireRole`, `SessionBoundary` |
| `src/mocks/` | Mock mode only: transport, fixtures, `window.__mock` controls. Loaded by a dynamic import in `main.tsx`; never imported elsewhere |
| `src/layouts/`, `src/components/`, `src/pages/` | Layouts, shared pieces, one page per screen (placeholders until their step) |
| `src/styles/global.css` | Variables re-typed from the mock-ups; nothing imported from `docs/mockups/` |

## Rules that are easy to break

- Never show a status or number the API didn't send; the audit engine decides, the UI only renders.
- Every request goes through `api.ts`. Sign-in, sign-up and sign-out pass `outsideSession: true`.
- A `stale` `ApiError` is never shown, cached or retried. Check `code === "stale"` before anything else.
- Nothing outside `src/mocks/` may import from it, or mock code reaches the production bundle.
  Check: the marker `cc-mock-fixture-only` is in a mock build and not in `dist/`.
- Fixtures use synthetic users only (`mock_student_a`, `mock_student_b`, `mock_admin`).
