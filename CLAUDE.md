# Course Compass

A degree-planning app for UW–Madison undergraduates (starting with CS majors). It audits a
student's courses against program rules, finds nearby majors/minors/certificates, and has an AI
advisor that answers planning questions by calling the audit engine. Final project for the
course; team: Bilal Ali (bali5, backend/AI/deploy/eval) and Runyu Zhang (rzhang568, frontend incl.
admin screens, docs).

## Read first

- `docs/proposal.md` — what we're building and why
- `docs/spec.md` — how we're building it (keep it in sync with the code)
- `requirements.md`, `rubric.md` — the course rules and grading; check them before scope changes
- `docs/mockups/html/` — static mock-ups (fake data); never import them into the real frontend

## Stack and layout (update when the code changes)

| Part | Choice | Path |
|---|---|---|
| Frontend | React + TypeScript (Vite). Implemented: scaffold, Sign-in, Academic Record (was My record; with Add several courses), API integration, Degree audit, Advisor, Planner, Explore programs (close and related views), Admin programs and imports, Admin rule review, and the Restyle with day and night themes (spec → Frontend structure, build order steps 1–6 with 2b, 7a, 7b and 6. Restyle). Directory context in `frontend/CLAUDE.md` | `frontend/` |
| Backend | Python 3.12 + FastAPI | `backend/` |
| Audit engine | Pure Python module, no web or model code | `backend/` (own package) |
| Database | MySQL | `docker-compose.yml` |
| Model | Gemini on Vertex AI, called only from the backend | — |
| Deploy | GCP Compute Engine VM via GitLab CI (Workload Identity Federation, no stored secrets) | `.gitlab-ci.yml` |

## Commands (these are what CI runs)

- Whole app: `docker compose up`
- Backend lint: `ruff check backend`
- Backend tests: `cd backend && MODEL_PROVIDER=mock pytest -q`
- Frontend type check: `cd frontend && npx tsc --noEmit`

## Design rules that must not break

- **The audit engine decides whether a requirement is met — never the model.** Every number and
  status shown to a student comes from the engine.
- Advisor tools are **read-only** and act only on the signed-in user; the user ID comes from the
  session, never from model arguments.
- Treat all text reaching the model (questions, pasted Guide text) as untrusted. Validate model
  output (schema, real course codes, engine re-check) before the app acts on it.
- AI-imported rules are used only after an admin approves them.
- When a rule is unclear, return **Needs review**; never guess "satisfied."
- Unit tests mock the model (`MODEL_PROVIDER=mock`). The real model is only used by `eval/`.

## Data rules

- Synthetic students only. No real student records or personal data, anywhere.
- Never invent UW–Madison requirements. Program rules come from guide.wisc.edu, with the catalog
  year recorded; anything illustrative must be labeled as such.

## How we work

- One branch and one small merge request per feature or fix; name a teammate as reviewer. Never
  push or force-push to `main`.
- Never commit secrets (`.env`, keys, service-account files).
- Don't write code while we're still designing — discuss in prose first (`design-discussion` skill).
- Push back if a plan has a flaw; don't just agree.
- Don't edit or remove `.claude/hooks/` or `ai_log/` — session logging is graded.

## Skills in this repo

`mr-description` (MR text), `design-discussion` (design before code), `write-spec` (write an
agreed design into its section of `docs/spec.md`), `goldfish-test` (is the
spec buildable from zero context?), `mean-review` (adversarial review against the spec),
`context-hierarchy` (nested `CLAUDE.md` files for directory context), `readme-audit` (check the
root `README.md` against T9 and the code),
`explain-with-diagram` (how a flow works, file → function), `handoff` (end a session with `/handoff`,
start the next one with "resume" — reads and writes `docs/handoff.md`, which is gitignored and personal).
