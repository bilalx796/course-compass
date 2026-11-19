---
name: design-discussion
description: Scope a new feature, load only the relevant context, and discuss its design in prose before any code is written
---

# Design Discussion

Design discussion only — **write no code and edit no source files** until the user says the
design is settled. Prefer Plan Mode.

## 1. Scope the feature

Ask what the feature touches if it isn't obvious. Identify which part(s) of the app it most
likely lives in or affects (for example the audit engine, the advisor agent, the rule importer,
a frontend screen).

## 2. Load only the relevant context

Read the root `CLAUDE.md`, the matching sections of `docs/spec.md` and `docs/proposal.md`, and
only the source files needed to confirm how things work today. Don't load unrelated parts of
the codebase.

## 3. First draft

Describe an approach in prose, not code. Say what's still uncertain, not just what you'd do.
Give at least one alternative and why it loses.

Push back honestly: if the user's idea has a flaw (it breaks the spec, adds scope the schedule
can't afford, weakens a guardrail, or lets the model decide something the audit engine should),
say so plainly before agreeing.

## 4. Hand off

Once the design is settled, write it into the matching section of `docs/spec.md` (stack, data
model, API, screens, AI pipeline or acceptance criteria) so it doesn't live only in this
conversation. Then run `goldfish-test` on that section in a fresh session.
