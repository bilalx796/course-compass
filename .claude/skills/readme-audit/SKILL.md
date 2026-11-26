---
name: readme-audit
description: Check the root README.md against requirements.md T9 and against the code, claim by claim, then fix only what is wrong, missing or not yet built. Use when asked to check, verify, audit or refresh the README.
---

# README Audit

The root `README.md` is a graded, reader-facing deliverable (requirements.md T9, plus the README
items in T4 and T6 and the submission checklist). Its readers are graders, expo judges and
classmates. This skill checks two things: that it has everything T9 asks for, and that every claim
in it is true of the code **today**.

Directory context files are not READMEs: they are nested `CLAUDE.md` files kept current by the
`context-sync` rule (layout in `context-hierarchy`).

## 1. Completeness: what T9 and the checklist require

Check `requirements.md` itself for the current wording, then confirm the README has each item:

| Item | Source |
|---|---|
| What the application does and for whom | T9 |
| The deployed URL (`https://<static-ip>.sslip.io`), and that it works; or, only for an application course staff approved as local-run, how to run it locally instead | T6, T9, checklist |
| How to run it locally, with the exact `docker compose up` steps on a new machine | T4, T9 |
| An architecture diagram | T9 |
| The data sources (synthetic students; guide.wisc.edu rules with catalog year; course data) | T4, T9 |
| Credits for reused code and open-source libraries | T4, T9 |

The template text ("This repository is the starting point…", "Replace this README") must be gone
by the final deadline.

## 2. Accuracy: verify every claim

1. Read `README.md` in full.
2. List each checkable claim: commands, ports, URLs, file and folder paths, env vars, services in
   `docker-compose.yml`, CI jobs, features, roles, model name, data sources.
3. Check each one against the code and config (`docker-compose.yml`, `.gitlab-ci.yml`, `frontend/`,
   `backend/`), and against `docs/spec.md` for the design. Use Grep and Read rather than shell globs.
4. Be strictest with universal claims ("every", "all", "never", "only"). Look for the one
   counterexample.
5. Anything the spec plans but the code doesn't have yet must be labeled **planned** in the README,
   never described as working.

Put each finding in one bucket:

| Bucket | Meaning |
|---|---|
| **Missing** | A T9 item (step 1) isn't there. |
| **Inaccurate** | The README says something the code contradicts. |
| **Not built** | Describes a planned feature, path or command as if it works. |
| **Incomplete** | True, but leaves out a step a reader needs (a prerequisite, an env var). |

Don't report style nits or rephrasings as findings.

## 3. Report

Before editing, give the user the findings. Each one gets a one-line statement and a clickable
`file:line` reference to the code (or the T9 line) that proves it. Say plainly what checked out,
but don't list every confirmed claim. If nothing is wrong, say so and stop.

## 4. Fix

- Edit in place with `Edit`. Change only the stale lines; don't rewrite sections that were right.
- Every new statement must be one you verified in step 2. Don't add claims you haven't checked, and
  never invent a URL, command or credit.
- No real student data and no secrets in examples (CLAUDE.md data rules).
- Keep the README for readers: link to the other deliverables (`docs/spec.md`,
  `docs/evaluation.md`, `docs/threat-model.md`) instead of copying them, but **only to files that
  exist** in the tree. Never add a link to a document that hasn't been written yet.

Re-read the edited file once, check each finding is addressed, then tell the user what changed.
Don't commit unless asked.
