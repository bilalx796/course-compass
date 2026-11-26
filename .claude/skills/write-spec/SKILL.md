---
name: write-spec
description: Write an agreed CourseCompass design into the matching section of docs/spec.md, precisely enough for a zero-context teammate to build from it
---

# Write Spec

Write a settled design into **`docs/spec.md`**, the one graded specification (requirements.md T3;
rubric.md R6 "complete and specific", R7 "matches the application"). Still no code (see the
`no-code-during-design` rule).

## Where it goes

- **The matching `##` section of `docs/spec.md`**, using its existing structure: Stack, Data model,
  API, Screens, Roles and access control, AI pipeline, Course data import, Program rules, Acceptance
  criteria, Scope summary. Add a `###` subsection inside a section rather than starting a new
  top-level one, unless the design truly fits none of them.
- **Keep the section's status line** (`**Status:** … Owner: … Reviewer: …`) as it is. Change the
  status text only when the state really changed (for example "agreed design, not built yet" →
  "built"). Never change Owner or Reviewer without the people named agreeing to it.
- **Substantive changes since the first version** (behavior, API shape, status codes, tables, scope)
  go in a line under **`## Changes since the first version`** at the end of the spec: what changed,
  which section, and why. If the affected section has its own change table (for example "Changes
  from the mock-ups", "Change from the proposal"), update that too.
- No per-feature design files and no separate version or files-touched tables: the spec and its
  "Changes since the first version" section are the record.

Other deliverables have their own homes. Don't put them in the spec:

| Content | File | Task |
|---|---|---|
| What the app does, how to run it, deployed URL, architecture diagram, data sources, credits | `README.md` | T9 |
| Proposal, updated if the plan changed | `docs/proposal.md` | T2, T9 |
| Evaluation analysis (how scored, scores, failures) | `docs/evaluation.md` | T7 |
| Eval cases, script and results | `eval/` (format in `eval/README.md`) | T7 |
| Data flow, trust boundaries, threats and mitigations | `docs/threat-model.md` | T8 |
| Each member's work, AI sessions used, how AI output was checked | `docs/<netid>.md` | T9 |

## The test to write against

Could a fresh session with *zero* memory of this conversation build it correctly from the spec,
`CLAUDE.md` and `docs/proposal.md` alone? If the text leans on something only this conversation
knows, write it down or cut it. Then run `goldfish-test` on the section.

Be exact where a wrong guess breaks something: request and response shapes, status codes, error
codes, rule meanings, statuses and the acceptance behavior. Internal details (local names, a mock
folder's name) can be left to the implementer.

## Mechanics

Draft the text in conversation first and agree on it. Edit only the sections the design touches.
If a section belongs to the other teammate (see its Owner), propose the change to them instead of
rewriting it yourself.
