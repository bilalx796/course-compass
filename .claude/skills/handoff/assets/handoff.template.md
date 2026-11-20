# HANDOFF — read this fully before any work

Generated: <ISO timestamp> · Branch: <current branch> · Git HEAD: <short SHA> · Written by: <who ran it>
To resume: say "resume" — it re-verifies this file against the repo before proceeding.
Trust rule: `[V]` = verified against the repo during the handoff run. `[?]` = unverified memory — treat as a lead.

<!-- Adapted from ostikwhy-blip/claude-code-handoff-skill (MIT). Delete all HTML comments in the output.
If many claims below are [?], add here: "Low-confidence handoff — verify aggressively." -->

## 1. Current goal

<!-- ≤5 lines. The single objective + definition of done.
GOOD: "Write the AI pipeline section of docs/spec.md; done when it passes goldfish run ≤3 and its MR is open. [V] section is still template (spec.md '## AI pipeline')."
USELESS: "Working on the spec." -->

## 2. Project status

### Spec sections
<!-- One line per `##` section of docs/spec.md, read from the file this run.
GOOD: "[V] Program rules — written, Status: agreed design; on branch spec-program-rules (not on main)."
GOOD: "[V] API — template only."
USELESS: "Most of the spec is done." -->

### Branches and MRs
<!-- From git this run; MR state is [?] unless the user confirmed it.
GOOD: "[V] spec-course-import: pushed, 0 unpushed, not merged into origin/main. [?] MR open, waiting on Runyu."
USELESS: "Some MRs are open." -->

### Next deadlines
<!-- From docs/proposal.md Schedule and rubric.md, relative to today.
GOOD: "[V] Nov 22 — DB schema + seed data + first engine tests (Bilal). Nov 25 — optional spec v1." -->

### Code and checks
<!-- [V] "no app code yet", or the tail of ruff / pytest (MODEL_PROVIDER=mock) / tsc from THIS run. -->

```
<paste the actual tail here — never from memory>
```

## 3. Decisions made & WHY (not yet in the spec)

<!-- Only decisions NOT yet written into docs/spec.md. Anything already in the spec: link the section, one line.
GOOD: "Extra stand-alone courses come from extra_courses.json, not whole subjects. Why: 34 subjects ≈170 requests and a huge snapshot. In spec: Course data import → Extra courses. [V]"
USELESS: "Decided how to import courses." -->

## 4. Failed approaches / dead ends — DO NOT RETRY THESE

<!-- What was tried → how it failed → why → don't-retry note.
GOOD: "Searching the enroll API with selectedTerm '0000' plus a has_child enrollmentPackage filter returns 0 hits. Use filters [] or a subject term filter instead. [V] probe 2026-11-19."
USELESS: "API search was weird." -->

## 5. Known traps in this repo

<!-- Non-obvious facts that would bite a stranger.
GOOD: "[V] spec-program-rules is stacked on spec-course-import; merge that MR first or the diff looks huge."
GOOD: "[V] Every prompt appends an ai_log commit to the current branch — expected, never remove them."
USELESS: "Be careful with git." -->

## 6. Next steps (ordered)

<!-- Numbered; each concrete enough to start without re-exploring: file/section, owner, date, approach.
GOOD: "1. Run design-discussion for '## AI pipeline' (rule-import prompt, advisor tools, failure handling). 2. Write it into docs/spec.md on a new branch from main. 3. goldfish-test run 1."
USELESS: "Continue the spec." -->

## 7. Open questions for the user

<!-- Decisions the model cannot make alone; the next session must NOT guess past these.
GOOD: "Has Runyu approved the 'typically offered' change in the course-import MR? Blocks building the importer. [?]"
USELESS: "Let me know if you have questions." -->

<!-- FINAL CHECKS before saving:
1. Delete all HTML comments (including this one).
2. Every claim tagged [V] or [?]. [V] only if verified during THIS run.
3. ≤150 lines target, 250 hard ceiling. Never cut sections 2, 4, 5, 6.
4. Designs are linked to docs/spec.md, not copied.
5. Each entry: "Would a stranger with only this line avoid the mistake we made?" -->
