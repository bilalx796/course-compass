---
name: spec-first-deviations
description: When code must differ from docs/spec.md, or the spec leaves a contract unclear, fix the spec first (with its owner) and then the code
paths:
  - "frontend/**"
  - "backend/**"
  - "eval/**"
---

# Spec First on Deviations

`docs/spec.md` is the graded description of what the app does (requirements.md T3; rubric.md R7
"matches the application"). When the code needs to differ from it, **update the spec first, then
the code**. Code that silently drifts from the spec makes it wrong for the reviewer, the grader and
the next session.

## What to do

1. **Stop and say it** before editing code: what the spec says (section name), what the code needs
   instead, and why (a flaw, a missing detail, something the codebase made impossible).
2. **Check the section's Owner** in its `**Status:**` line. If the owner is the other teammate,
   propose the change to them and wait for agreement; don't rewrite their section on your own.
3. **Edit only the affected parts** of the matching section, keeping its structure and its
   Status / Owner / Reviewer line.
4. **Record substantive changes** with a line under `## Changes since the first version`: what
   changed, which section, why. If the section has its own change table ("Changes from the
   mock-ups", "Change from the proposal"), update it as well.
5. **Then change the code**, and name the spec section in the commit or MR.

## Gaps you would have to guess at

If the spec leaves something unclear that a wrong guess would break, don't guess. Name the
exact gap (section, endpoint or field, the two readings) and ask the section owner. Examples:

- An **API contract**: a field's type or nullability, a status code, the error `code`, an
  endpoint's role.
- A **rule meaning**: how a program-rule node, grade or credit case is audited, or when a status is
  `needs_review`.
- An **acceptance behavior**: what "done" looks like in Acceptance criteria, or the exact text a
  screen must show.

Internal implementation details the spec doesn't fix are **not** gaps: a mock folder's name, local
names, component splits, helper modules. Decide those while building (for example during the
frontend scaffold) and mention them in the MR.

## What counts as a deviation

- Behavior, API shape, status codes, error codes, or the order of checks.
- A file or module the spec names that is added, moved, renamed or removed.
- A new limitation accepted, or a listed limitation fixed.
- A different test strategy from the spec's test tables.
- An eval case format different from `eval/README.md`.

**Not** a deviation: local names, formatting, or refactors that change neither behavior nor a path
the spec names.

## Also applies after the fact

If a review (`mean-review`, a teammate, a grader) finds code that already drifted from the spec
and the team wants to keep the code's behavior, the same order applies: follow steps 1–4 to update
the spec, with the owner's agreement, and land it in the same MR as any code change.
