---
name: explain-with-diagram
description: Explain how part of the codebase works with an ASCII flow diagram whose every node names the file and function doing that step. Use whenever the user asks how something works, how a flow runs, how X is enforced, or where something happens in the code.
---

# Explain with Diagram

When explaining how part of this codebase works, lead with a diagram, then explain in prose.

## 1. Gather from context first

Start from the root `CLAUDE.md` and `docs/spec.md` for the area in question. Then
**confirm every file and function name against the source** (grep / read the definition) before
it goes in the diagram — docs can be stale, and a wrong name in a diagram is worse than
none. If a name can't be confirmed, leave it out rather than guessing.

If the code doesn't exist yet, you may draw the flow the spec plans, but title it
**"Planned (from docs/spec.md, not built)"** and use only names the spec itself gives.

## 2. Draw the diagram

- Plain ASCII inside a ```text fenced block (Mermaid doesn't render in the terminal).
- **Every node names its location**, in this form:

  ```text
  ┌──────────────────────────────────────┐
  │ Run the audit for one program        │   ← what happens (short)
  │ audit_engine → audit_program()       │   ← file → function
  └──────────────────────────────────────┘
  ```

  Paths are relative to the app root (`backend/`, `frontend/src/`), and the function is
  the one that actually does the work, not the caller that delegates.
- Arrows carry the **mechanism** on the edge: `──REST POST /api/advisor/ask──▶`,
  `──tool call: run_audit──▶`, `──SQL──▶`, `──Gemini──▶`.
- Show decision points as branches with their condition (`require_role("admin")?` → yes / 403;
  `rule version is draft?` → approve / 409).
- **Mark every trust boundary the flow crosses**: browser → API, API → MySQL, API → Gemini on
  Vertex AI, and untrusted text entering a prompt (the advisor question, pasted Guide text,
  `requisites_text`, tool results). Until `docs/threat-model.md` exists, take the boundaries from
  `docs/spec.md` → **AI pipeline → Untrusted text** and **Roles and access control**. Once it
  exists, check the diagram against it too, and say if the two disagree.
- Keep it to one screen (roughly ≤ 15 nodes). If the flow is bigger, draw an overview first and
  then one diagram per sub-flow.

## 2b. Comment every function

A file → function label says *where*; the reader also needs *what it does*. Every function in a
diagram gets a comment, in one of two ways:

- **Inside the diagram** — a short `# …` note on the node or edge, when it fits in a few words
  (`# 403 for admins`, `# user id from session, not args`).
- **Under the diagram** — number the nodes (`①②③…`) and follow the diagram with a
  "What each step does" list, one entry per number: the function, then 1–2 sentences on what it
  actually does — its inputs, the check or decision it makes, what it reads/writes (MySQL, a
  model call, a tool result), and what it returns or raises. Prefer this when the explanation is
  longer than a few words.

Comments come from reading the function body, not from its name. If a function does something
surprising (ignores input, has no guard, silently returns), say so in its comment. Call out
anywhere a design rule from the root `CLAUDE.md` is enforced, or should be and isn't (the engine
decides every status; tools are read-only and use the session's user; imported rules need admin
approval).

## 3. Then explain

After the diagram, add short prose or a table for what a diagram can't show: why it works this
way, gotchas, and weak spots. Reference code as clickable links (`[file.py:42](path#L42)`).

## Example

**Planned (from docs/spec.md, not built):** the advisor's `run_audit` tool call. Names come from
spec → Roles and access control, AI pipeline → Advisor and Engine interface. Copy the **format**;
re-check every name against the code once it exists.

```text
 BROWSER (frontend/src)
 ┌─────────────────────────────────┐
 │ ① Ask the advisor               │  # adds X-Compass-Client: web
 │ api.ts → fetch wrapper          │
 └────────────────┬────────────────┘
                  │ REST POST /api/advisor/ask {question}
 ═ ═ ═ ═ ═ ═ ═ ═ ═│═ ═ ═ ═ ═ ═ ═ ═ ═ TRUST BOUNDARY: browser → API
                  ▼                  BACKEND (backend/)
 ┌─────────────────────────────────┐
 │ ② Signed-in student only        │──SQL──▶ MySQL (sessions, users)
 │ app/auth.py → current_user,     │  # 401 no session, 403 admin
 │   require_role("student")       │
 └────────────────┬────────────────┘
                  ▼
 ┌─────────────────────────────────┐
 │ ③ Flag, wrap, run the loop      │  # question is untrusted data
 │ app/ai/guards.py →              │
 │   find_instruction_lines(),     │
 │   wrap_untrusted()              │
 │ app/ai/advisor.py → RunContext  │  # holds user id from session
 └────────────────┬────────────────┘
                  │ Gemini (chat with tools)
 ═ ═ ═ ═ ═ ═ ═ ═ ═│═ ═ ═ ═ ═ ═ ═ ═ ═ TRUST BOUNDARY: API → model
                  ▼ tool call: run_audit {program_slug}
 ┌─────────────────────────────────┐
 │ ④ Read-only tool                │──SQL──▶ MySQL (record, rules)
 │ app/ai/advisor_tools.py →       │  # no user arg in the schema
 │   run_audit                     │
 └────────────────┬────────────────┘
                  ▼
 ┌─────────────────────────────────┐
 │ ⑤ Engine decides every status   │  # pure: no web, DB or model
 │ audit_engine → audit_program()  │
 └─────────────────────────────────┘
```

**What each step does**

1. **`api.ts`** — the one fetch wrapper: adds `X-Compass-Client: web` and `credentials:
   "same-origin"`, and turns the API's error format into a thrown error.
2. **`current_user` / `require_role("student")`** — loads the session from the `cc_session` cookie
   (401 if none) and refuses admins (403), since admins never see student data.
3. **`find_instruction_lines()` / `wrap_untrusted()`** — flags instruction-like sentences (logged,
   never blocked) and wraps the question so it can't close its own wrapper. The `RunContext` holds
   the session's user id; the model never supplies one.
4. **`run_audit`** — validates `program_slug` (unknown or unpublished → `{"error": "not_found"}`),
   loads that student's record and the published rules, writes nothing.
5. **`audit_program()`** — returns the `ProgramAudit` (statuses, `x_of_y`, `courses_remaining`)
   that the answer's placeholders and citations must come from.
