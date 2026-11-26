---
name: context-sync
description: Keep the context hierarchy (nested CLAUDE.md files) from going stale as source changes
paths:
  - "backend/**"
  - "frontend/**"
---

# Keep the Context Hierarchy in Sync

Directory context lives in nested **`CLAUDE.md`** files (see the `context-hierarchy` skill), never in
`README.md`.

After any change to a file under a directory that has its own `CLAUDE.md`, check whether that file
still accurately describes the directory — then say so and offer to update it, rather than waiting
to be asked. A parent directory's `CLAUDE.md` only needs revisiting if the change affects what a
reader would be told from the top down (a new module, a changed responsibility) — not for every
line-level edit.

When a new source directory appears that `context-hierarchy` would give a `CLAUDE.md`, offer to add
one. When a path the root `CLAUDE.md` lists as planned is created, offer to update that table.

Never regenerate a context file by re-reading the whole directory's source from scratch — read
the existing file first and edit only what's actually stale.
