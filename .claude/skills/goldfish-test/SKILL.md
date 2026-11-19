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
