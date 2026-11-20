# HANDOFF — read this fully before any work

Generated: 2026-11-20T19:23:39Z · Branch: spec-stack-acceptance · Git HEAD: 202dea7 · Written by: Claude, session with Bilal
To resume: run /handoff — it re-verifies this file against the repo before proceeding.
Trust rule: `[V]` = verified against the repo during the handoff run. `[?]` = unverified memory — treat as a lead.

## 1. Current goal

The spec is finished and merged; the **build phase starts now**. Next objective: the Nov 21 milestone —
hello-world stack (React → FastAPI → MySQL in `docker compose`) deployed to the VM by the CI deploy job,
with lint and test jobs — exactly as `docs/spec.md` → Stack → **Hosting and deploy** (spec.md:22) says.
Done when a merge to `main` deploys and `https://<static-ip>.sslip.io/api/health` returns 200.

## 2. Project status

### Spec sections (read from origin/main this run)
- [V] Every `##` section is filled and on `main`; Data model, API, Screens, Roles, AI pipeline, Course data import and Program rules each carry `**Status:** agreed design, not built yet`. Stack, Acceptance criteria and Scope summary are filled (no `...` rows).
- [V] "Changes since the first version" is still `- ...` — intentional until the Dec 8 final version.
- [V] One spec fix is **not on main yet**: commit 77eb9d7 on `spec-stack-acceptance` replaces the enroll-API "(link — TODO)" line with "The instructor confirmed verbally that we may read this data." (spec.md:1239). main still shows the TODO.

### Branches and MRs
- [V] Merged into origin/main (merge commits seen): `ai-log-sync`, `spec-ai-pipeline`, `spec-data-model`, `spec-api`, `spec-stack-acceptance` (at 12ed262).
- [V] Every other local branch is fully contained in origin/main (0 commits ahead).
- [V] `spec-stack-acceptance` (current) is 9 commits ahead of origin/main: 77eb9d7 (spec fix above) + ai_log commits (8 log files not on main). Some log commits are unpushed. Needs a **new** MR from the same branch.
- [V] Local `main` is 86 commits behind origin/main, 0 ahead — just stale; `git branch -f main origin/main` is safe.
- [?] Whether Runyu explicitly approved each listed proposal/mock-up change (they're listed in "AI changes from the proposal" spec.md:1185, "Change from the mock-up" :254, "Changes from the mock-ups" :491). The MRs merged, which suggests yes.

### Next deadlines (docs/proposal.md Schedule)
- [V] **Nov 21** — hello-world stack deployed by CI; lint + test jobs (Bilal).
- [V] **Nov 22** — DB schema, seed data for courses and CS BS, first engine unit tests (Bilal).
- [V] Nov 25 — optional spec v1 (done if the TODO fix merges); sign-in + record screens (Bilal, Runyu).
- [V] Nov 29 audit/discovery screens + rule importer · Dec 1 core workflow end to end; proposal-feedback changes by Dec 1 11:59 PM earn back half the points (rubric.md) · Dec 4 eval · Dec 6 threat model, fairness, freeze · Dec 8 final spec, README, member docs, video · Dec 11 expo.

### Code and checks

```
[V] no app code yet — backend/ and frontend/ do not exist (ls, this run). eval/ holds only README.md.
```

## 3. Decisions made & WHY (not yet in the spec)

- **Bilal writes all spec sections; goldfish tests: max 2 runs per section, report/fix only serious blockers.** Why: save tokens. The repo `goldfish-test` skill was deliberately left at 3 runs; the rule lives in Claude's memory. [V] memory files this run.
- **Parallel work for Runyu** (message drafted this session; whether sent is [?]): frontend scaffold + all screens against mock data typed from the spec's API/engine tables; then regenerate types from `/api/openapi.json` with `openapi-typescript` once the backend serves it. Eval cases can be written now. Runyu *may* take `cs-bs.json` + fixture students — not decided (see §7).
- Order agreed: spec first (done), then deploy. [V] spec merged.

## 4. Failed approaches / dead ends — DO NOT RETRY THESE

- `gemini-2.5-flash` and `gemini-3.6-flash` are retired on Vertex (Oct 20 and Nov 19, 2026); spec pins `gemini-3.8-flash`. [?] from the Vertex model-versions page, read 2026-11-20.
- Gemini tools + `response_schema` in one call: no official doc confirms it works → the advisor ends with a `submit_answer` tool instead. Don't redesign around combining them without testing. [V] spec AI pipeline.
- Rebuilding Gemini 3 history from text/tool_calls drops thought signatures → multi-turn fails. Replay `ChatTurn.raw`. [V] spec Model and client.
- Running `docker compose` from per-release directories without a fixed project name → new empty DB volume every deploy and port clashes. Spec fixes it with `name: compass` + run from `/opt/compass/current`. [V] spec Hosting and deploy.
- VM `git pull` of the private repo needs a stored credential → deploy streams `git archive` over IAP SSH instead. [V] spec Hosting and deploy.
- Running a goldfish test in the session that wrote the section is invalid; and don't start a subagent goldfish run while the user already runs one in another session (duplicate cost). [V] goldfish-test SKILL.md.
- Importing whole subjects for every named course (~34 subjects, ≈170 requests) — use `extra_courses.json`. [V] spec "Extra courses outside our subjects" (spec.md:1351).
- Enroll API search with `selectedTerm "0000"` + a `has_child … enrollmentPackage` filter returned 0 hits; use `filters: []` or a subject term filter. [?] probe 2026-11-19, not re-run.

## 5. Known traps in this repo

- [V] Every prompt makes the logging hook append an `ai_log:` commit to the **current** branch. After a branch's MR merges, those later commits strand unless you open another MR from the branch (as now with `spec-stack-acceptance`). Never delete or rewrite them.
- [V] Never push local `main`. Reset it to origin/main before branching.
- [V] spec.md has two pre-existing duplicate headings ("Change from the proposal", "Depends on other sections"). Sections above them shift their GitLab anchors (`-1`, `-2`), so **every new heading must be unique** and links checked after edits.
- [V] Spec ownership line still says "Bilal writes them" for the CS BS fixture students (spec.md:2885) — change it if Runyu takes them (R7: spec must match what was built).
- [?] glab is not installed: MRs are opened from the push link; MR text comes from the `mr-description` skill.
- [?] The P3 `deployment_instructions.md` (WIF steps the course requires) is not in this repo; ask Bilal for the P3 repo path.

## 6. Next steps (ordered)

1. Open a new MR from `spec-stack-acceptance` for 77eb9d7 (verbal-OK line) + its log commits; push first if logs are unpushed. Then `git branch -f main origin/main`.
2. **Nov 21 deploy** (Bilal), new branch from origin/main, e.g. `deploy-hello-world`: follow spec Stack → Hosting and deploy. Order: GCP set-up first (static IP, firewall 80/443 + IAP 22, `compass-vm` SA with `roles/aiplatform.user`, `compass-deploy` SA roles, WIF pool/provider limited to this repo + `main`) — if any of it is blocked on the course project, it needs course staff. Then a minimal FastAPI `/api/health` + Vite page + MySQL in `docker-compose.yml` (`name: compass`), the deploy job, the CI changes (node:22, mysql service), certbot bootstrap, `docs/deploy.md`.
3. **Nov 22** (Bilal): Alembic migrations in the Data model order; course import `fetch` (instructor OK given) and `load`; engine skeleton + first tests; `cs-bs.json` + fixtures (owner per §7).
4. Run `app.ai.check` on the VM only once the AI code exists (spec "First live model run").
5. Keep the spec in sync while building (R7); log differences in "Changes since the first version".

## 7. Open questions for the user

- Who writes `cs-bs.json` and the fixture students — Bilal or Runyu? Affects the Nov 22 plan and spec.md:2885. [?]
- Where is the P3 repo with `deployment_instructions.md`? Needed for the exact WIF set-up. [?]
- Was the drafted message to Runyu sent, and has Runyu started the frontend against mocks? [?]
- GCP project ID, and does the course project allow IAP SSH and creating WIF pools? Blocks Nov 21. [?]
