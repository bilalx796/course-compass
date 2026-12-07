# Bilal Ali (bali5)

I worked on the backend, the AI features, the evaluation and the deploy. Runyu built the frontend
screens, including the admin screens. I wrote almost all of [`docs/spec.md`](spec.md) before any
code, and I used Claude Code for nearly all of my work. Every session is logged in
[`ai_log/`](../ai_log/).

## What I built

- **Proposal and spec.** The proposal, then the spec section by section: course data import,
  program rules, AI pipeline, data model, API, screens, roles, stack and acceptance criteria.
- **Audit engine** (`backend/audit_engine/`). Plain Python, with no web or model code. It decides
  every requirement's status, including course sets, credit totals, GPA rules and prerequisites,
  and returns *Needs review* when a rule is unclear.
- **Course data and program rules.** The course import from guide.wisc.edu (we couldn't get access to
  the enroll API, so we scraped the public Guide pages instead), and the rule files for the CS BS
  and the Statistics, Data Science and Mathematics certificates, plus 63 prerequisite rule documents
  for CS BS courses. I checked the prerequisite rules against the catalog and approved them on Dec 5.
- **Backend API** (`backend/app/`): sign-in and sessions, the student record, audits, discovery,
  the planner's projection, the admin rule store, and the synthetic demo accounts.
- **AI pipeline.** The Gemini client on Vertex AI, the advisor (an agent that can only call
  read-only engine tools for the signed-in student), the check that marks sentences the engine
  can't back up, and the AI rule import with its admin review.
- **Evaluation** (`eval/`, [`docs/evaluation.md`](evaluation.md)): 21 cases, a scoring script that
  uses code only (the model never grades itself), and several full runs on the live app.
- **Threat model** ([`docs/threat-model.md`](threat-model.md)).
- **CI and deploy.** Lint and test jobs, and a deploy job that ships `main` to the GCP VM through
  Workload Identity Federation, with no stored key.
- **Frontend, near the end:** *Add several courses* on My Record, and the *Close to finishing* and
  *Related to your major* views on Explore.

## The AI sessions I used

Session IDs are the first 8 characters; each session's prompts are in `ai_log/` under that ID.

| Dates | Session | What for |
|---|---|---|
| Nov 18 | `2c53eb31` | Proposal, mock-up direction, Claude Code skills for the repo |
| Nov 19 | `ee9d09a7` | Spec design: stack, course data import, program rules |
| Nov 19 | `d35fb9aa`, `7f18b499`, `f48a79da`, `284a3044`, `1e0961c6`, `43680f6a` | Goldfish tests (a fresh session tries to build from the spec alone) |
| Nov 20 | `4fabf1ac` | The rest of the spec: AI pipeline, data model, API, screens, stack |
| Nov 20 | `7772a6f4`, `cb0614bf`, `266a9c4d`, `22267664` | Goldfish tests of those sections |
| Nov 20 | `76ff5291` | The handoff skill, CI |
| Nov 29 | `bdbdafa5` | Proposal feedback, the first stack and the deploy job |
| Nov 29 | `64d805ca` | Audit engine, prerequisites and validation, course import, rule store |
| Nov 30 | `d6a1f582` | Guide scraper, demo accounts, the advisor, a mean review |
| Dec 1 | `8ba6bb42`, `7aff5fbe` | The advisor live on the VM; swapping the admin screens and the evaluation between us |
| Dec 1–2 | `dee1a3c3` | Merge conflicts, live advisor rerun, fixing a test design |
| Dec 2–3 | `656d5aba` | Evaluation runs, prompt versions v2 to v4 |
| Dec 3–5 | `bf6dbf4a`, `dc7a5e77` | Reviewing and approving the prerequisite rules; my notes on the restyle |
| Dec 6 | `d811662f` | Claim-check fix, *Add several courses* and the Explore views |
| Dec 6 | `f077a2b1` | Live checks: eval rerun, the new screens, a live Gemini rule import; README and this document |

## How I checked the AI's work

- **Design before code.** For each feature I discussed the design with Claude first, then wrote it
  into the spec. Before building, a fresh session with no memory (a "goldfish test") tried to build
  from the spec alone, and I fixed the gaps it found.
- **Tests and CI.** Every MR runs Ruff, the backend tests (667 on Dec 6, with the model mocked) and the
  TypeScript check, plus the course's SAST and secret detection. I ran the same checks locally
  before pushing.
- **Adversarial review.** I ran a "mean review" that looks for problems against the spec, not for
  reasons it works, and Runyu reviewed my MRs.
- **Reading the output myself, not trusting a summary.** In the evaluation I read every advisor
  answer. That is how we found failures the checks missed, such as a true catalog quote that was
  marked unverified. When Claude counted results by hand it once said 9 when the real number was
  8, so after that I had counts done with a script.
- **Checking on the real app.** After each deploy, I checked features on the live site, not only
  in tests: the advisor, the new record and Explore screens, and the AI rule import.
- **When the AI made things worse, I measured it and went back.** Prompt v3 asked the advisor to
  cover every requirement; the evaluation showed 6 of 9 answers then stated a wrong prerequisite, so
  v4 changed course. The live Gemini rule import on Dec 6 left out the credit and GPA rules, so I
  replaced its draft with the reviewed rules before approving it.
- **Rules from the source.** Every program and prerequisite rule quotes guide.wisc.edu, and I
  approved AI-written rules only after checking them against that text.
