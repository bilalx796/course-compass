# Course Compass

**Live app:** https://34.170.245.215.sslip.io, deployed from `main` by the CI deploy job
(health check: [`/api/health`](https://34.170.245.215.sslip.io/api/health)).

Course Compass helps UW–Madison undergraduates plan their courses, starting with Computer Sciences
majors. It checks a student's courses against their program's rules, shows which other majors and
certificates they are close to, lets them try out a plan, and has an AI advisor that answers
planning questions such as *"What should I take next semester?"*. A second user, an admin (in
practice an advisor or staff member), keeps the program rules the app uses.

Unofficial: students should confirm everything with DARS and their academic advisor.

## Team

- Bilal Ali (bali5@wisc.edu): backend, audit engine, AI pipeline, evaluation, CI/CD and deploy
- Runyu Zhang (rzhang568@wisc.edu): frontend, including the admin screens; mock-ups and video

## What it does

| Screen | For | What it does |
|---|---|---|
| Academic Record | Student | Add courses one at a time or paste several at once; declare up to 3 programs |
| Degree Audit | Student | Every requirement of a program with its status: *Satisfied*, *In Progress*, *Needs Review* or *Not Yet* |
| Explore Programs | Student | Programs the student is close to finishing, and programs related to their major |
| Planner | Student | Plans of future terms; shows which requirements a plan would complete and checks prerequisites |
| Advisor | Student | Answers planning questions in plain text, with sources; can hand a suggested plan to the planner |
| Admin | Admin | Imports a program's rules from Guide text with AI, reviews and edits the draft, approves and exports it |

**How the AI is kept in check.** The audit engine, plain Python with no model code, decides whether
a requirement is met; the model never does. The advisor can only call read-only tools on the
signed-in student's own data, and every number or status in its answer is filled in from the
engine. The app checks each sentence and marks any claim it can't confirm. AI-imported rules are
used only after an admin approves them on the review screen. Details:
[Checking the answer](docs/spec.md#checking-the-answer),
[Human in control](docs/spec.md#human-in-control), [evaluation](docs/evaluation.md) and
[threat model](docs/threat-model.md).

**Rules in the app (catalog year 2026–27):** the Computer Sciences BS, and the Statistics, Data Science
and Mathematics certificates, plus prerequisite rules for the courses the CS BS names.

## Try it

On the live app's sign-in page, pick one of the five **demo accounts** (synthetic students, for
example `demo_cs_early` or `demo_cs_senior`) to sign in with one click, or create your own
account. The admin screens need an admin account, which is created on the server only (below).

## Architecture

```mermaid
flowchart LR
  B[Browser<br/>React + TypeScript] -->|HTTPS| N[Nginx<br/>static frontend, /api proxy]
  N -->|/api| A[FastAPI app]
  A --> E[Audit engine<br/>pure Python]
  A --> D[(MySQL 8.4)]
  A -->|advisor and rule import only| G[Gemini on Vertex AI<br/>gemini-3.8-flash]
  CI[GitLab CI<br/>lint, tests, SAST] -->|deploy from main,<br/>Workload Identity Federation| VM[GCP Compute Engine VM<br/>docker compose]
```

All four services (`nginx`, `api`, `mysql`, and `certbot` on the VM only) run from one
[`docker-compose.yml`](docker-compose.yml). The model is called only from the backend; the VM's
service account gives it access, so no key is stored anywhere. The full design is in
[`docs/spec.md`](docs/spec.md); the deploy set-up is in [`docs/deploy.md`](docs/deploy.md).

| Path | What |
|---|---|
| `frontend/` | React 18, TypeScript 5, Vite 5, React Router 6, TanStack Query 5 |
| `backend/app/` | FastAPI app: API, users and sessions, rule store, AI pipeline (`app/ai/`) |
| `backend/audit_engine/` | The audit engine: no web, database or model code |
| `backend/course_import/`, `backend/data/` | Course import and the committed course and rule data |
| `eval/` | Advisor evaluation cases, scoring script and results |
| `docs/` | Proposal, spec, evaluation, threat model, deploy notes, mock-ups |

## Run it locally

You need Docker with the Compose plugin (Docker Desktop includes it).

```sh
git clone <this repository> && cd project-5-coursecompass
cp .env.example .env
docker compose up --build
```

Then open **http://localhost:8080** and sign in with a demo account. On start-up the `api` container
creates the tables, loads the courses and rules, and seeds the demo students.

- **The AI features need Google Cloud.** `.env.example` sets `MODEL_PROVIDER=mock`, under which the
  advisor and the rule import never call a model: the advisor shows its fallback (the student's
  audit summary) and imports fail. Everything else works.
- **An admin account:** `docker compose exec api python -m app.users create-admin <username>`
  (it asks for a password of at least 12 characters).
- **Start again from empty:** `docker compose down -v` deletes the database volume.

### Checks (what CI runs)

```sh
ruff check backend
cd frontend && npm ci && npx tsc --noEmit
cd backend && MODEL_PROVIDER=mock pytest -q
```

The backend tests need a MySQL 8.4 database; give its address in `MYSQL_HOST`, `MYSQL_PORT`,
`MYSQL_DATABASE`, `MYSQL_USER` and `MYSQL_PASSWORD` (CI's values are in
[`.gitlab-ci.yml`](.gitlab-ci.yml)). Unit tests never call the real model; only `eval/` does.

### Dependency audit (Dec 7, 2026)

`pip-audit` finds no known vulnerabilities in the backend. `npm audit` flags `react-router-dom`
6.30 (open redirects, server-rendering hydration, a slow route-matching regex); every 6.x release is
affected and the fix is the breaking v7. We stayed on 6.30 because none of these can be triggered
here: every `navigate()` target is a path our code builds, never one taken from the URL or user
input, the frontend is a single-page app with no server rendering, and slow route matching could
only slow the user's own tab.

## Data sources

- **Students:** synthetic only. The demo students are in
  [`backend/data/seeds/demo_students.json`](backend/data/seeds/demo_students.json); no real student
  record or personal data is used anywhere.
- **Program rules:** written from the public pages of the [UW–Madison Guide](https://guide.wisc.edu),
  catalog year 2026–27, with each page's URL and text stored with its rules
  ([`backend/data/rules/`](backend/data/rules/)). The Statistics certificate's current version came
  through the AI import and was corrected and approved by an admin.
- **Courses:** 401 courses from the public course pages of guide.wisc.edu (fetched 2026-12-01): the
  COMP SCI, MATH and STAT courses, plus the courses from other subjects that the rules name
  ([`backend/data/courses/`](backend/data/courses/)).

## Credits

- **Libraries:** frontend: React, React Router, TanStack Query, Vite, TypeScript, openapi-typescript.
  Backend: FastAPI, Uvicorn, Pydantic, SQLAlchemy, Alembic, PyMySQL, cryptography, argon2-cffi,
  httpx, Beautiful Soup and Google Gen AI SDK; pytest and Ruff for checks. Services: Nginx, MySQL,
  Certbot and Let's Encrypt.
- **Model:** Gemini (`gemini-3.8-flash`) on Google Cloud Vertex AI.
- **Course materials:** the starting repository, its CI template and the Claude Code session-logging
  hook (`.claude/hooks/`) come from the course.
- **Claude Code skill:** `.claude/skills/handoff/` is adapted from
  [claude-code-handoff-skill](https://github.com/ostikwhy-blip/claude-code-handoff-skill) by
  ostikwhy-blip (MIT License, copy in that folder).
- **AI assistance:** the code and documents were written with Claude Code; every session is logged in
  [`ai_log/`](ai_log/).
- **Logo:** designed by Runyu Zhang.
