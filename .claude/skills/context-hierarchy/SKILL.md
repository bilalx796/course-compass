---
name: context-hierarchy
description: Build or refresh a leaves-to-root context hierarchy of nested CLAUDE.md files so Claude Code auto-loads the right context per directory
---

# Context Hierarchy

Recursive summarization, leaves to root, as nested `CLAUDE.md` files — Claude Code loads a
directory's `CLAUDE.md` automatically once it reads a file there, so context loading stops
being something anyone has to remember to do by hand.

## Why CLAUDE.md, not README.md

Directory context always goes in **`CLAUDE.md`**. `README.md` files are for human readers: the
root `README.md` is a graded deliverable (requirements.md T9) and `eval/README.md` and
`docs/*/README.md` come from the course template. Don't turn any of them into context files.

This hierarchy is an optional working aid: neither `requirements.md` nor `rubric.md` asks for it.

## Scope

Only directories that **exist in the tree** get a `CLAUDE.md`. Check the tree first: if `frontend/`
or `backend/` doesn't exist yet, there is nothing to write for it; add files as real directories
land.

Find the candidate directories from the current tree first, then from `docs/spec.md`, which plans
this layout (**planned, not built**, check before writing about any of it):

- **Backend** (spec → Stack, Engine interface, Course data import → Modules and files,
  AI pipeline → AI modules and files):
  - `backend/` itself, and `backend/app/` (API, `auth.py`, `rules_store.py`, `courses.py`,
    `schemas/`)
  - `backend/app/ai/` (advisor, importer, guards, model clients; `prompts/` has no file of its own)
  - `backend/audit_engine/` (pure engine package; no web, database or model code)
  - `backend/catalog/` and `backend/course_import/`
  - `backend/data/` (course snapshot, program rules, seeds; covers its subfolders)
  - `backend/tests/` (covers its per-area subfolders unless one grows its own gotchas)
- **Frontend:** the spec names no `frontend/src/` layout. Decide the folders when the scaffold is
  built, then give `frontend/` (and any folder with its own gotchas) a `CLAUDE.md`.
- **Never:** `docs/mockups/` (fake data, never imported), `ai_log/` and `.claude/hooks/` (graded
  logging, don't touch), `eval/` (its `README.md` is the course's format doc).

Keep each file short, since it is loaded automatically. Don't restate the root `CLAUDE.md` or
`docs/spec.md`; point to the spec section instead. Describe only what the code really does; if a
file mentions something the spec plans but the code doesn't have yet, label it **planned**.

## Procedure

1. Start at the deepest source directories. For each, write a `CLAUDE.md`:
   - **Purpose** — one or two sentences
   - **Contents** — one line per file, what it does
   - **How it fits in** — its role relative to the parent, with the spec section it implements
   - **Gotchas** — anything incomplete, a TODO, an invariant not to assume away (for example
     "the engine decides every status; nothing here may compute one")
2. Confirm each file with the user before moving up — a quick check, not a rubber stamp.
3. One level up, write that directory's `CLAUDE.md` by reading the child files just written —
   not by re-reading their source. Re-deriving from source at every level defeats the
   compression.
4. Repeat to the root of the source tree (`frontend/`, `backend/`). The repo root's
   `CLAUDE.md` is maintained by hand; only update its Stack-and-layout table when a planned path
   becomes real.

## Refreshing

Don't regenerate the whole tree. Update only the directories that actually changed, and their
ancestors only if the change affects the parent's summary. See the `context-sync` rule, which
does this automatically as you work.

## Deliberate vs. automatic loads

When another skill needs to scope context explicitly (e.g. before a design discussion or a
zero-context test), read the relevant `CLAUDE.md` files directly rather than relying on
automatic on-demand loading — that's a bonus during implementation, not a substitute for
deliberately choosing what to load.
