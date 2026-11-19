---
name: goldfish-test
description: Test docs/spec.md (or one section of it) for zero-context comprehension in a genuinely fresh session — could a new teammate build from it?
---

# Goldfish Test

The rubric (R6) asks whether `docs/spec.md` is "specific enough that a new teammate could
build from it." This skill checks exactly that.

It only works in a session with no memory of the discussion that produced the spec. If this
session already has that context, say so and tell the user to start a fresh session first —
don't fake the test.

## What to load

- `docs/spec.md` — the whole file, or only the section being tested (for example "AI pipeline")
- The root `CLAUDE.md` and `docs/proposal.md` — standing documentation any new teammate would have
- Source files only to confirm something the spec says already exists

Nothing else: not the conversation that produced the spec, and not files outside the section's
scope. "Zero-context" means free of the *discussion*, not free of the project's own standing
documentation.

## The three checks

1. **Comprehension** — explain the feature back. Does it match what was agreed?
2. **Critic** — what holes does the spec have? Ambiguous cases, unstated assumptions, a table
   or endpoint mentioned but not defined, a must-have feature with no acceptance criterion?
3. **Readiness** — could implementation start right now, precisely, with no follow-up questions?

Stay read-only. List every gap found; the user fixes them in `docs/spec.md` before
implementation starts.

## Rank every gap

Put each gap in one of three groups, blockers first:

- **Blocker:** a reasonable implementer would have to guess, and a wrong guess breaks something:
  bad data, failing CI, or a broken design rule from `CLAUDE.md`. These must be fixed before coding.
- **Should-fix:** an implementer would have to ask, but a wrong guess is cheap to correct. These can
  be settled in the MR or during the build. Write each answer into `docs/spec.md`.
- **Minor:** wording, taste or small details. Fix them or skip them.

A gap that belongs to a **different** section (for example a Stack choice the section depends on)
is reported as a dependency of that section, not as a blocker of this one.

## How many runs (the team's stopping rule)

Each section gets **at most 3 runs**, each in a fresh session:

1. **Run 1.** Fix the blockers. Fix should-fix items only where they are quick.
2. **Run 2.** If it finds **no blockers**, stop: the section is done. If it finds blockers, fix them
   and do run 3.
3. **Run 3.** Fix any blockers it finds, then stop. **There is no run 4.** If run 3 still finds
   blockers inside the section, that is a sign the section is too big: consider splitting it.

At the start of the report, say which run this is if the user mentions it (for example "re-test" or
"run 2"), and end with a one-line verdict: **"Blockers: N — fix and re-run"**, **"Blockers: N — fix,
no further runs (run 3)"**, or **"No blockers — section done."**
