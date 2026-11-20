---
name: handoff
description: Use when ending or pausing a Course Compass session whose work must continue in a fresh session — user says "handoff", "/handoff", "write a handoff", "I'm ending this session", "wrap up" — or when starting a session and the user says "resume", "where did we leave off", "pick up where we left off". Writes or resumes docs/handoff.md. Also relevant when a session shows degradation symptoms (contradicted an earlier decision, re-explored something settled, misremembered a file).
---

# Handoff

<!-- Adapted from "handoff" by ostikwhy-blip (https://github.com/ostikwhy-blip/claude-code-handoff-skill),
MIT License — see LICENSE in this folder. Changes for this repo: the file lives at docs/handoff.md and
is gitignored, so each teammate keeps a personal copy (no .handoffs/ folder); a "Project status"
section checks spec sections, branches and deadlines; decisions point to docs/spec.md instead of
duplicating it; verification uses the commands in CLAUDE.md; this repo's rules are listed. -->

## Overview

Write (or resume from) `docs/handoff.md` so your next fresh session can continue
**without repeating dead ends**. The file is written for the next Claude session, not for a grader.
It is **local only**: `docs/handoff.md` is gitignored, so each teammate keeps their own and it is
never committed or pushed.

**Core principle: this skill runs when memory is least reliable. Nothing goes in the file from memory
alone — every claim is verified against the repo NOW, or explicitly marked unverified.**

**`docs/spec.md` is the source of truth for designs.** The handoff says *where we are*; it never
restates a design that is already in the spec — it links the section instead.

## Mode selection

The user's word decides, not whether the file exists:

- "handoff", "/handoff", "write a handoff", "wrap up" → **CREATE mode** (write a new file)
- "resume", "where did we leave off", "pick up where we left off" → **RESUME mode** (read the old file)
- "resume" but no `docs/handoff.md` → say so and stop; don't create one.

## Proactive suggestion rule

If you notice degradation (contradicted an earlier decision, re-derived something settled,
misremembered a file), say ONE sentence — *"This session may be degrading (⟨specific symptom⟩). Want
me to run /handoff so a fresh session picks up cleanly?"* — and STOP. Never write the file without
confirmation.

## Repo rules the handoff must respect

- Never edit or remove `ai_log/` or `.claude/hooks/` (graded session logging).
- Never commit or push to `main`; one branch and one small MR per change.
- Synthetic students only; never invent UW–Madison requirements.
- Don't write app code for a feature whose spec section isn't agreed (`design-discussion` first).

## CREATE mode

### Step 1 — Carry forward

If `docs/handoff.md` exists: read its **Failed approaches**, **Known traps** and **Open questions**.
Carry forward entries still relevant and unresolved, re-tagged `[?]` unless re-verified in Step 2.
The old version is overwritten; don't create an archive folder.

### Step 2 — Verify BEFORE writing (anti-hallucination protocol)

A claim may be tagged `[V]` only if confirmed by a command or file read during THIS run. What you
merely remember is `[?]`.

1. **Git.** Run `git status`, `git branch --show-current`, `git log --oneline -15`, `git fetch -q`,
   and for each local branch `git rev-list --left-right --count origin/main...<branch>`. Note
   unpushed commits and branches not yet merged into `origin/main`. Ignore `ai_log:` commits when
   describing work.
2. **Spec status.** In `docs/spec.md`, list each `##` section and whether it is still template
   (`...` rows/bullets), has a `**Status:**` line, or is filled. Read it from the file — don't recall.
   **Spec work usually sits on unmerged branches**, so also check every branch from step 1 that
   changes the spec (`git diff --stat origin/main...<branch> -- docs/spec.md`), read its version with
   `git show <branch>:docs/spec.md`, and say per section **where** it exists: "on main" or "only on
   branch X". Never report a section as missing just because the current branch lacks it.
3. **Deadlines.** Read the Schedule table in `docs/proposal.md` and the dates in `rubric.md`; list the
   next ones from today's date.
4. **Re-read, don't recall.** Re-open every file the handoff will mention. Any path or line number
   must come from this run's read.
5. **Ground truth.** If `backend/` exists, run `ruff check backend` and
   `cd backend && MODEL_PROVIDER=mock pytest -q`; if `frontend/` exists, run
   `cd frontend && npx tsc --noEmit`. Paste the output tail. If neither exists, write
   "[V] no app code yet". "Tests pass" is written only from output produced in this run.
6. **MR state** can't be read from git (`glab` isn't installed): write open/approved/merged MRs as
   `[?]` unless the user confirms in this session, and say so.
7. **No invention.** Can't verify it and don't clearly remember it? Omit it.
8. If many claims are `[?]`, write at the top: "Low-confidence handoff — verify aggressively."

### Step 3 — Write `docs/handoff.md`

Copy `assets/handoff.template.md` exactly. Fill every section; read the template's HTML comments for
good vs. useless entries, then delete them from the output.

**Length budget: target ≤150 lines; hard ceiling 250.** Over budget? Drop prose → compress
Decisions to one line each → NEVER cut Project status, Failed approaches, Known traps, or Next steps.

**Quality gate for every entry:** *"Would a stranger with only this line avoid the mistake we made?"*
If not, add the file, the section, the reason — or delete the entry.

### Step 4 — Summarize

Show the user a 5-line summary of the handoff. Do **not** commit or push `docs/handoff.md` — it is
gitignored and personal. If `git status` ever shows it as tracked, tell the user instead of
committing it.

## RESUME mode

1. **Read `docs/handoff.md` fully** before any other work.
2. **Re-verify — the file may be stale or written by a degraded session.** Re-run Step 2's checks
   (git against the SHA in the header, spec status, tests if code exists). Confirm each `[V]` claim
   still holds; resolve `[?]` claims if cheap. Report drift explicitly: *"handoff said X, repo now
   shows Y."* Typical drift: a branch was merged, a spec section was filled, a teammate pushed.
3. **Surface the Open questions** to the user. Do not guess past a blocked step.
4. **Confirm the plan.** Restate the next steps adjusted for drift and deadlines; get a go-ahead.
5. **Proceed.** Leave `docs/handoff.md` in place — the next CREATE run rewrites it.

## Rationalizations — all of these mean STOP

| Excuse | Reality |
|---|---|
| "I remember the session clearly, no need to re-verify" | This skill runs because memory is degraded. Verify or tag `[?]`. |
| "Tests were passing earlier" | Earlier ≠ now. Re-run them or write `[?]`. |
| "I'll copy the design into the handoff so it's all in one place" | The spec is the source of truth. Link the section; two copies drift apart. |
| "A summary is enough — 'worked on the spec'" | Which section, which decision, which dead end, which file. |
| "Context is nearly full, skip verification" | An unverified handoff poisons the next session. Cut prose, not verification. |
| "I'll pad thin sections so the file looks complete" | Write "not started, no design chosen" honestly. |
| "The user is in a hurry — auto-run the handoff" | Suggest, never auto-execute. |
| "I'll commit the handoff so a teammate can see it" | It's personal and gitignored. Status for teammates goes in MR descriptions. |

## Red flags — catch yourself

- A path, line number or spec status you didn't re-read this run
- "Tests pass" without test output in this run
- An MR described as merged/approved without the user confirming it
- A design restated instead of linked to `docs/spec.md`
- `docs/handoff.md` creeping past 250 lines
- Resuming work without re-verifying against the header SHA
