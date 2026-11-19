# HANDOFF — read this fully before any work

Generated: 2026-11-19T23:20:15Z · Branch: handoff-skill · Git HEAD: 3072b32 · Written by: Claude, session with Bilal
To resume: run /handoff — it re-verifies this file against the repo before proceeding.
Trust rule: `[V]` = verified against the repo during the handoff run. `[?]` = unverified memory — treat as a lead.

## 1. Current goal

Finish `docs/spec.md` before the graded final version (Dec 8; optional v1 Nov 25), while the first
code milestones (Nov 21 deploy, Nov 22 schema + CS BS rules + first engine tests) start. The next
design is the **AI pipeline** section. [V] `## AI pipeline` on origin/main is still template.

## 2. Project status

### Spec sections (read from origin/main this run)
- [V] Stack — Backend and Database rows filled (SQLAlchemy 2.0 sync, PyMySQL, Alembic, MySQL 8.4); Frontend, Model, Hosting rows still `...`.
- [V] Data model — only `courses`, `course_codes`, `programs`, `rule_versions`; users, record entries, plans, rule imports missing.
- [V] API, Screens, Roles and access control, AI pipeline, Scope summary — template only.
- [V] Course data import — written, `**Status:** agreed design, not built yet` (spec.md lines 69–844 on main).
- [V] Program rules — written, same status (spec.md lines 845–1806 on main).
- [V] Acceptance criteria — rows for Program rules and audit engine, Prerequisite checks, Course data import; other must-haves missing.
- [V] No spec changes on any unmerged branch (handoff-skill doesn't touch docs/spec.md).

### Branches and MRs
- [V] Merged into origin/main: `spec-course-import`, `spec-program-rules`, `goldfish-stopping-rule` (each its own merge commit).
- [V] `handoff-skill` (current): 2 non-log commits not on main (the handoff skill + its fix) plus this file. User confirmed the MR is opened this session; review state [?].
- [V] **29 `ai_log/` files exist only locally**, in unpushed `ai_log:` commits on already-merged branches: claude-setup 14, spec-program-rules 7, goldfish-stopping-rule 6, proposal 4, handoff-skill 2, local main 1 (some overlap; 29 distinct files not on origin/main). origin/main has 35 log files (Nov 16, 18, 19).
- [V] Local `main` is 2 commits ahead of origin/main (ai_log only) — must not be pushed directly.

### Next deadlines (docs/proposal.md Schedule, rubric.md)
- [V] Nov 21 — hello-world stack deployed by CI deploy job; lint + test jobs (Bilal).
- [V] Nov 22 — DB schema, seed data for courses and CS BS, first engine unit tests (Bilal). Spec adds: `backend/data/rules/programs/cs-bs.json` + `backend/tests/audit_engine/fixtures/cs_bs_students.json` by Nov 22.
- [V] Nov 25 — optional spec v1 (no points); sign-in and record screens (Bilal, Runyu).
- [V] Nov 29 — audit/discovery screens; rule importer with admin review. Spec adds: CS BS prerequisite documents by Nov 29.
- [V] Dec 1 — core workflow end to end; proposal-feedback changes earn back half points if made by Dec 1, 11:59 PM (rubric.md line 23).
- [V] Dec 4 eval set · Dec 6 threat model, fairness, freeze · Dec 8 final spec, README, member docs, video.

### Code and checks

```
[V] no app code yet — backend/ and frontend/ do not exist (ls, this run). No lint/tests to run.
```

## 3. Decisions made & WHY (not yet in the spec)

- All design decisions so far are in `docs/spec.md` — see `## Course data import` and `## Program rules` (incl. their "Change from the proposal" and "Depends on other sections" subsections). [V]
- Process: goldfish-test stopping rule (≤3 runs per section; stop after run 2 if no blockers) is in `.claude/skills/goldfish-test/SKILL.md` on main. [?] (merged per git; file not re-read this run)
- Remaining spec order agreed in chat: AI pipeline → Data model → Roles → API → Acceptance + Scope; Runyu does Screens + the three Stack rows in parallel. Big sections get full goldfish runs; small ones share one. [?]

## 4. Failed approaches / dead ends — DO NOT RETRY THESE

- Importing whole subjects for every course the six programs name → ~34 subjects, ≈170 requests and thousands of unneeded courses. Use `extra_courses.json` (one request per stand-alone course). [V] spec.md line ~203/209 on main.
- Enroll API search with `selectedTerm "0000"` plus a `has_child … enrollmentPackage` filter returned 0 hits; use `filters: []` or `{"term": {"subject.subjectCode": "<code>"}}`. [?] probe earlier in session, not re-run.
- `pytest-socket` for the CI network guard: its host allow-list compares hostnames but `connect()` gets IPs, so it would block MySQL. Spec uses a custom `socket.connect` wrapper that resolves `MYSQL_HOST` to IPs. [?] (reasoning from the goldfish run; the spec text no longer names pytest-socket)
- Running a goldfish test in the same session that wrote the section — invalid (the skill forbids it); always use a fresh session. [V] goldfish-test SKILL.md on main.
- `Skill: handoff` fails on `main` until the handoff-skill MR merges — the skill files only exist on that branch. [V] this run.

## 5. Known traps in this repo

- [V] Every prompt makes the logging hook append an `ai_log:` commit to the **current** branch. After a branch is merged, keep pushing it or its later logs strand locally (see section 2). Never delete or rewrite those commits.
- [V] Never push local `main`; it carries ai_log commits. Get them to main through a branch + MR.
- [V] guide.wisc.edu robots.txt allows `/courses/`, disallows `/search/`; public.enroll.wisc.edu has no robots.txt. Course-staff written OK is still `(link — TODO)` (spec.md line 89) and is required before the first live `fetch`.
- [?] UW–Madison grades have no +/−: A, AB, B, BC, C, D, F (+ S, CR, P, T, U, N, W, I, NR). Already reflected in Program rules → Grades.
- [?] glab is not installed: MRs are opened by hand from the push link; MR text comes from the `mr-description` skill.

## 6. Next steps (ordered)

1. **Rescue the 29 stranded session logs**: new branch from origin/main (e.g. `ai-log-sync`), merge in the local branches `claude-setup`, `proposal`, `goldfish-stopping-rule`, `spec-program-rules`, `main` (they only add `ai_log/` files), push, MR. Then reset local `main` to origin/main. Ask the user before doing it.
2. Merge the handoff-skill MR (this file goes with it).
3. `design-discussion` for `## AI pipeline` (rule-import prompt + Gemini structured output in the Program rules format; advisor agent tools/loop/limits; prompt-injection guardrails per input path; behavior when the model is slow/wrong/down). New branch from main; write the section; goldfish run 1.
4. In parallel (Runyu): `## Screens` from `docs/mockups/html/`, Stack rows Frontend/Model/Hosting.
5. Then Data model (users, record_entries with term/status/grade/credits/at_uw, plans, rule_imports) → Roles → API → Acceptance + Scope, before Nov 25 if possible.
6. Code (after the spec MRs are approved): course importer, `cs-bs.json` + test students by Nov 22.

## 7. Open questions for the user

- OK to run step 1 (rescue stranded ai_log commits via an `ai-log-sync` branch + MR)? It touches only `ai_log/` files by merging existing commits — no edits to them. [V] files are ai_log only.
- Has course staff given the written OK for the enroll API? The spec link is still TODO (spec.md line 89). [V] TODO present.
- Did Runyu explicitly approve the three proposal changes (typically offered shown as a hint; no minors; ineligible programs hidden)? The MRs are merged, but approval of those specific points is [?].
- Is there a Proposal feedback issue with requested changes? Changes made by Dec 1 earn back half the points (rubric.md line 23). [?]
