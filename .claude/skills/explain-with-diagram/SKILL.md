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

## 2. Draw the diagram

- Plain ASCII inside a ```text fenced block (Mermaid doesn't render in the terminal).
- **Every node names its location**, in this form:

  ```text
  ┌──────────────────────────────────────┐
  │ Create room                          │   ← what happens (short)
  │ routers/game.py → create_room()      │   ← file → function
  └──────────────────────────────────────┘
  ```

  Paths are relative to the app root (`backend/`, `frontend/src/`), and the function is
  the one that actually does the work, not the caller that delegates.
- Arrows carry the **mechanism** on the edge: `──REST POST /api/advisor──▶`, `──tool call: run_audit──▶`,
  `──SQL──▶`, `──Gemini──▶`.
- Show decision points as branches with their condition (`role == ADMIN?` → yes / no).
- Mark the boundary between frontend, backend, storage (MySQL) and the model provider (Gemini on
  Vertex AI) when the flow crosses it. These are also the trust boundaries in `docs/threat-model.md`.
- Keep it to one screen (roughly ≤ 15 nodes). If the flow is bigger, draw an overview first and
  then one diagram per sub-flow.

## 2b. Comment every function

A file → function label says *where*; the reader also needs *what it does*. Every function in a
diagram gets a comment, in one of two ways:

- **Inside the diagram** — a short `# …` note on the node or edge, when it fits in a few words
  (`# rejects GUEST`, `# writes SessionScore`).
- **Under the diagram** — number the nodes (`①②③…`) and follow the diagram with a
  "What each step does" list, one entry per number: the function, then 1–2 sentences on what it
  actually does — its inputs, the check or decision it makes, what it reads/writes (MySQL, a
  model call, a tool result), and what it returns or raises. Prefer this when the explanation is longer than
  a few words.

Comments come from reading the function body, not from its name. If a function does something
surprising (ignores input, has no guard, silently returns), say so in its comment.

## 3. Then explain

After the diagram, add short prose or a table for what a diagram can't show: why it works this
way, gotchas, and weak spots. Reference code as clickable links (`[file.py:42](path#L42)`).

## Example

From an earlier project (a quiz game). Copy the **format**, not the names.

```text
 PLAYER APP (frontend/player/src)
 ┌─────────────────────────────────┐
 │ ① Join room                     │
 │ pages/game/GameLayout.tsx       │
 └────────────────┬────────────────┘
                  │ socket: join_room {role: PLAYER}
 ─ ─ ─ ─ ─ ─ ─ ─ ─│─ ─ ─ ─ ─ ─ ─ ─ ─ BACKEND (backend/app)
                  ▼
 ┌─────────────────────────────────┐
 │ ② Authenticate socket           │  # access OR temp token
 │ websocket/middleware.py →       │
 │   authenticate_socket()         │
 └────────────────┬────────────────┘
                  ▼
 ┌─────────────────────────────────┐
 │ ③ Route by role                 │
 │ websocket/gateway.py →          │
 │   on_join_room()                │
 └────────────────┬────────────────┘
                  ▼ role == PLAYER
 ┌─────────────────────────────────┐
 │ ④ Check roster / course access  │──SQL──▶ MySQL
 │ services/game_service.py →      │
 │   authorise_player()            │
 └─────────────────────────────────┘
```

**What each step does**

1. **`GameLayout.tsx`** — opens the Socket.io connection with the stored token and, once
   connected, emits `join_room` with the room code and `role: 'PLAYER'`.
2. **`authenticate_socket()`** — decodes the JWT from the socket auth dict, accepts `access` and
   `temp` tokens, loads the user from MySQL; raises on failure so `connect()` rejects the socket.
3. **`on_join_room()`** — validates the payload, loads the session by room code, and branches on
   the requested role. For PLAYER it first rejects sessions not in `LOBBY`/`IN_PROGRESS`.
4. **`authorise_player()`** — returns a display name if allowed: guests and admins always pass;
   otherwise an active `CourseRoster` row (by netid) or a PLAYER/HOST `UserCourseAccess` row for
   the session's course; else raises `ForbiddenError`.
