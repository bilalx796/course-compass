---
name: mean-review
description: Adversarial review of a finished implementation — hunt for problems instead of confirming it works
---

# Mean Review

A different posture than building: given finished code (and the spec it was built against),
actively hunt for problems rather than confirm it works.

## Procedure

- Find every problem — readability, missed edge cases, error handling, anything the spec
  implied but the code didn't actually do
- State findings plainly; don't soften them into vague suggestions
- Distinguish must-fix from nice-to-have, but report both
- Where code and `docs/spec.md` disagree, say which side needs fixing and name the spec section
  that decides it (see the `spec-first-deviations` rule)

Re-run tests after fixes — changing behavior without re-verifying just trades one bug for
another.

## CourseCompass checks

Any break of these is must-fix. Look for the one counterexample:

1. **The audit engine decides every status.** Nothing else computes or rewrites a status,
   X/Y or "satisfied"; an unclear rule gives Needs review.
2. **Advisor tools are read-only and bound to the signed-in user.** No tool writes; the user
   comes from the session, never from model arguments.
3. **AI-imported rules are used only after an admin approves them.**
4. **Tests use synthetic students only.**

For everything else, including frontend and data rules, check the design and data rules in
the root `CLAUDE.md`.
