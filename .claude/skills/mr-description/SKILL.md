---
name: mr-description
description: Write a merge request title and description for this repo. Use whenever opening, drafting, or updating a GitLab merge request (MR) or pull request, or when asked for MR text to paste into GitLab.
---

# MR descriptions

The reader is a teammate reviewing the MR. They should understand it after
**30 seconds of reading**. The diff has the details; the description says what
changed and why, in words a classmate gets on first read.

## Steps

1. Look at what the branch actually changes against `main`:
   `git log --oneline main..HEAD` and `git diff --stat main...HEAD`, then read the diff itself.
   Ignore `ai_log/` commits. They are automatic session logs, not part of the change.
2. Write the title and description using the format below.
3. Output it as a markdown block ready to paste into GitLab's "New merge request" form
   (`glab` is not installed). Also show the link GitLab printed on push, if there was one.

## Format

```markdown
**Title:** <Short imperative summary, e.g. "Add team schedule">

## What
<1–2 short sentences: what this MR does and why. Name the task number (T0–T11) if it maps to one.>

## Changes
- <3–6 bullets, each a short phrase about what the app or project can now do>

## Notes
<Only if the reviewer truly needs it: a decision to weigh in on, a branch this one includes, something left unfinished. One or two lines. Otherwise leave this section out.>
```

Do not add a "How to check" section or a "Generated with Claude Code" footer.

## Style rules

- **Short beats complete.** Aim for about 100 words in all. Group related work into one
  bullet ("Tests for all of the above", not a bullet per test file). Leave out
  implementation details, edge cases, test counts and lint results; the diff and CI
  show those.
- **One short line per bullet.** No sub-clauses, no "so that…" explanations, no lists of examples.
- **Plain language.** Say what it does, not how: "Repo tools refuse paths that leave the
  repo", not "resolve_inside rejects lexical climbs and symlinks resolving outside root".
- **Avoid code names and jargon.** Name a function or file only when the reviewer needs it
  to find something.
- **Be honest.** If tests weren't run or something is unfinished, say so in one line under Notes.
- Don't pad with filler like "This MR aims to…" or "Please review soon".

## Example

```markdown
**Title:** Add tool safety checks and the tool loop (T4, T5)

## What
Keeps agents from reading files outside a repo, from following instructions hidden in course files, and from running tools they shouldn't. Covers part of T4 and the tool loop in T5.

## Changes
- Repo tools refuse paths that leave the repo or go into `.git/`
- Text from course files is marked as data, and it can't break out of that marking
- The tool loop only runs allowed tools, stops after a set number of calls, and logs every call
- Tests for all of the above

## Notes
Includes the `feature/path-confinement-untrusted` branch, so that one doesn't need its own MR.
```
