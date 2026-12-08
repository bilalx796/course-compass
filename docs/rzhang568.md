# Runyu Zhang (rzhang568)


## What I built

I owned the React and TypeScript frontend and wrote the [Frontend structure](spec.md#frontend-structure) section of the spec. I documented the architecture, session and API behavior, screen designs, mock scenarios, and acceptance checks, then updated the spec as the implementation changed. I worked in separate branches and merge requests, with the relevant spec changes ahead of the implementation. I also adapted the repository's Claude Code rules and skills for CourseCompass, wrote `frontend/CLAUDE.md`, and updated the root `CLAUDE.md` as frontend work landed. [Repository setup log](../ai_log/2026-11-23_23-17-09_beca497b.md)

On Nov 30, I built the frontend scaffold with Vite, routing, TanStack Query, student and admin layouts, and a mock API with fixtures and test controls. I added role-based routing and session isolation, including clearing session data when users switched accounts. Then I built sign-in and My Record, where students can find courses, add or remove individual records, and update their declared programs. I fixed a race between signing in and retrying sign-out, and later fixed the My Record delete confirmation when its buttons were covered at 1280 px. [Scaffold design log](../ai_log/2026-11-26_11-18-42_beca497b.md) · [Sign-in and My Record log](../ai_log/2026-11-30_18-12-12_beca497b.md)

On Dec 1, I connected the frontend to the real API, generated TypeScript types from the committed OpenAPI snapshot, and added a CI check that regenerates the types and fails if they differ. Bilal and I agreed on the expected-user contract. On the frontend I added the `X-Compass-User` header and handled `409 user_mismatch` by hiding protected pages, checking the account, and showing an account-change notice. I also handled returning users to a remembered page only when the route was allowed for their role, and updated the frontend code flagged by Semgrep. [API integration log](../ai_log/2026-12-01_01-33-45_beca497b.md)

I built Degree Audit, Advisor, and Planner on Dec 1. Degree Audit shows program progress and the tree of requirements. I raised the need for a `source_url` in the program list and added the audit header's link to the UW Guide. I built the Advisor frontend to show answers with sources and unverified text marked, carry questions over from the audit, and open suggested plans in Planner as unsaved drafts. In Planner, I built editing and saving for what-if plans, term and course selection, prerequisite and offering information, and a projected audit alongside the current path. I also fixed a Planner crash and updated the would-count UI to show a problem for the specific candidate course. [Degree Audit log](../ai_log/2026-12-01_13-30-26_beca497b.md) · [Advisor log](../ai_log/2026-12-01_21-00-16_beca497b.md) · [Planner log](../ai_log/2026-12-01_21-46-48_beca497b.md)

I built the Explore Programs page on Dec 2. Its cards show progress, remaining requirements, and audit flags, with links to the full audit and handoffs to Advisor and Planner. I shared the audit flag text between the audit and Explore. Bilal added Explore's *Close to finishing* and *Related to your major* views and built *Add several courses* in My Record. He also added the Advisor audit-summary fallback when there is no answer. [Explore log](../ai_log/2026-12-01_23-45-21_beca497b.md) · [Bilal's member report](bali5.md)

On Dec 1, Bilal and I swapped responsibilities. I took the two admin frontend steps and he took evaluation. On Dec 2, I built Admin Programs and Imports, where admins can see published versions and drafts, start program or prerequisite imports, track their progress, and recover from failed imports. I built Admin Rule Review so admins can inspect validation warnings and test-audit results, compare a draft with highlighted source text, edit the JSON, and save, publish, discard, or export the draft. For those highlights, I also extended the backend rule-version response and added API tests. After Bilal's review, I disabled editing while a save, publish, or discard was in flight so it could not overwrite text typed during the request. [Ownership swap log](../ai_log/2026-12-01_21-42-48_beca497b.md) · [Admin imports log](../ai_log/2026-12-02_00-35-54_beca497b.md) · [Admin review log](../ai_log/2026-12-02_11-03-14_beca497b.md)

From Dec 2 to 4, I restyled the student and admin pages with day and night themes, a shared confirmation dialog, updated navigation and icons, and a logo based on my hand drawing. I also added stacked layouts in My Record, made the audit tree collapsible, and reduced the corner radii. In the Dec 5–6 feedback round, I updated the green accent and night colors, made the sidebar sticky, moved the theme and sign-out controls, refined status badges and destructive buttons, and simplified the Explore cards. I also aligned status wording across the frontend and flagged matching backend and spec text for Bilal. [Restyle log](../ai_log/2026-12-04_00-59-49_beca497b.md) · [Feedback log](../ai_log/2026-12-06_00-27-39_beca497b.md) · [Wording review log](../ai_log/2026-12-06_00-45-43_beca497b.md)

## AI tools I used and what for

**Claude Code.** I used Claude Code during the Design Elephant phase to work through
the frontend page designs and write the Frontend structure section of the spec. Before
implementation, I ran Goldfish tests in fresh sessions to check whether each step could
be built from the spec alone. After implementation, I used Mean Review to catch issues
in the code. I also used Claude Code for several rounds of demos and then made several
rounds of UI updates based on what I saw.

Logs are in `ai_log/`.
  - One main working session (`beca497b`, Nov 23 to Dec 6): design discussions in prose
    (`design-discussion` skill), writing the agreed design into the spec (`write-spec`),
    implementing each step, browser checks against mock mode and the real API, MR descriptions
    (`mr-description`), and drafting messages to Bilal (e.g.
    [2026-12-01_12-20-14](../ai_log/2026-12-01_12-20-14_beca497b.md)).
  - Separate fresh sessions for reviews, so the reviewer had no memory of the design talk:
    - Goldfish, Frontend structure (scaffold):
      [2026-11-29_23-20-15](../ai_log/2026-11-29_23-20-15_df7d95e6.md),
      [2026-11-29_23-41-30](../ai_log/2026-11-29_23-41-30_c0635562.md)
    - Goldfish, Step 2: [2026-11-30_14-50-43](../ai_log/2026-11-30_14-50-43_ee4a0f84.md),
      run 2 [2026-11-30_15-23-09](../ai_log/2026-11-30_15-23-09_05abb30b.md)
    - Goldfish, Step 3a: [2026-12-01_00-55-15](../ai_log/2026-12-01_00-55-15_640a2792.md)
    - Goldfish, Step 3b: [2026-12-01_12-25-15](../ai_log/2026-12-01_12-25-15_0a49632c.md),
      run 2 [2026-12-01_12-49-11](../ai_log/2026-12-01_12-49-11_24d026d7.md)
    - Read-only review, "don't fix anything, just tell me the problems":
      [2026-11-30_00-41-29](../ai_log/2026-11-30_00-41-29_90b43d2c.md)
    - Mean Review, Step 3b: [2026-12-01_17-00-23](../ai_log/2026-12-01_17-00-23_4d3316d7.md)
  - A second session (`581caa6d`, Dec 5) to look into the Semgrep findings while the main session
    worked on the restyle: [2026-12-05_23-10-52](../ai_log/2026-12-05_23-10-52_581caa6d.md).
**OpenAI Codex.** I used Codex to check my individual report against the project spec,
  Git commits, and assignment rubric, and to polish the wording.
  [Codex conversation excerpt](rzhang568-codex.md)
**Where it helped.** I used Claude Code to talk through how the frontend should work and
  turn my UI ideas into a spec and working code. The Goldfish tests helped me find gaps in
  the spec before implementation, and the Mean Review helped me catch issues in the code
  after I built the UI.
**Where it fell short.** Claude Code was good at turning my ideas into working code.
  I found it less helpful with visual design. Even when it followed my directions, the
  pages still tended to have the same generic AI-generated look. I had to ask it to
  change one thing at a time, try each version in the browser, and decide what to keep.
  For UI design, my own judgment was the most reliable guide.
  [Example from the restyle](../ai_log/2026-12-05_23-32-04_beca497b.md)

## How I checked the AI's work

Facts (process):
- Design before code: no code until the design was agreed in prose and written into the spec
  (`.claude/rules/no-code-during-design.md`).
- **Goldfish test** on every spec step in a fresh session (links above); blockers fixed before
  coding. The first Step 3b Goldfish test found three blockers in the Degree audit spec. I
  clarified how to test manual Retry after automatic retries, aligned the mock program data, and
  specified what the screen should show when the program list failed to load. A second fresh
  session found no blockers, and I started implementation after that.
  [Spec fixes](../ai_log/2026-12-01_12-40-01_beca497b.md) · [Second Goldfish test](../ai_log/2026-12-01_12-49-11_24d026d7.md) · [Implementation](../ai_log/2026-12-01_13-30-26_beca497b.md)
  Step 3a: the blocker fix in [2026-12-01_00-57-11](../ai_log/2026-12-01_00-57-11_beca497b.md).
- **Mean Review** (adversarial) of finished code in a fresh session.
- **Browser checks** with Playwright against mock mode for each screen, and runs against the real
  backend ([2026-12-01_09-59-58](../ai_log/2026-12-01_09-59-58_beca497b.md)).
- CI on every MR: `tsc --noEmit`, build, and the template's SAST and secret-detection jobs.
- Bilal reviewed each MR, and his findings came back as fixes
  ([2026-12-02_22-18-23](../ai_log/2026-12-02_22-18-23_beca497b.md)).
- Restyle: a script checking every text color pair for WCAG 4.5:1 contrast in both themes, and
  screenshots of each page in day and night.

Facts (cases where a check caught something):
- The Step 2 Mean Review found that sign-in and a retried sign-out could overlap. If sign-out
  finished last, it could clear the new session cookie. I added a shared lock so only one operation
  could run at a time. The regression check passed with the lock and caught an unexpected sign-out
  request when I temporarily removed it. [Fix and regression check](../ai_log/2026-11-30_13-45-32_beca497b.md)
- Step 2 review: two session-isolation bugs (a declared-programs save could land on another user's
  account after switching), fixed before merge:
  [2026-11-30_18-36-54](../ai_log/2026-11-30_18-36-54_beca497b.md),
  [2026-11-30_19-13-11](../ai_log/2026-11-30_19-13-11_beca497b.md).
- Step 3a follow-up: the account check had to keep the first user it saw:
  [2026-12-01_09-43-18](../ai_log/2026-12-01_09-43-18_beca497b.md).
- While checking My Record in the browser against the real API, I reproduced a layout bug at
  1280 px. With a long course title, the side panel covered both buttons in the delete confirmation.
  I fixed the layout in a separate MR, then checked at the same width that both buttons were visible
  and clickable, that *No* canceled, and that *Yes* deleted the entry.
  [Browser reproduction and verification](../ai_log/2026-12-01_10-31-15_beca497b.md)
- Spec gaps found while designing Step 3b went to Bilal (the program's `source_url` and two
  wording issues); he confirmed all three were right:
  [2026-12-01_13-32-31](../ai_log/2026-12-01_13-32-31_beca497b.md).
- Semgrep flagged "timing attack" in the sign-in page (Dec 1 and Dec 5). Checked it: a false
  positive on the public demo-password check; resolved by renaming, not by weakening the scan:
  [2026-12-01_22-24-27](../ai_log/2026-12-01_22-24-27_beca497b.md),
  [2026-12-05_23-56-26](../ai_log/2026-12-05_23-56-26_581caa6d.md).
- After the restyle, I checked Bilal's backend and spec text against the new frontend wording
  (lowercase status words, em dashes) and sent him the list:
  [2026-12-06_00-45-43](../ai_log/2026-12-06_00-45-43_beca497b.md).
- (add any case where you caught the AI inventing or guessing something)
