"""Demo students (docs/spec.md, Data model → Seed data). All of them are synthetic.

`python -m app.demo seed` runs at start-up after `app.rules_store seed`. For each student in
`backend/data/seeds/demo_students.json` it creates the account if missing (`is_demo` true) and
replaces its password, record entries, declared programs and plans with what the file says, so
visitors' changes last until the next deploy. Any problem stops start-up and changes nothing.
"""

from __future__ import annotations

import logging
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.courses import lookup_codes
from app.models import Plan, RecordEntry, User
from app.users import (
    DATA,
    get_by_username,
    hash_password,
    program_names,
    username_problem,
    utcnow,
)
from catalog.codes import normalize_code

log = logging.getLogger("app.demo")
SEED_FILE = DATA / "seeds" / "demo_students.json"


class SeedError(Exception):
    """A demo seed problem that must stop start-up, like a bad rule file."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SeedEntry(_Strict):
    code: str
    term: str
    status: Literal["completed", "in_progress"]
    grade: str | None
    credits: float
    at_uw: bool


class SeedStudent(_Strict):
    username: str
    declared_programs: Annotated[list[str], Field(max_length=3)]
    record: list[SeedEntry]


class SeedFile(_Strict):
    password: Annotated[str, Field(min_length=10, max_length=128)]
    students: list[SeedStudent]


def read_seed(path: Path = SEED_FILE) -> SeedFile:
    try:
        return SeedFile.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise SeedError(f"{path.name}: {exc}") from exc


def _check_student(s: SeedStudent, password: str) -> None:
    if problem := username_problem(s.username):
        raise SeedError(f"{s.username!r}: {problem}")
    if password.lower() == s.username:
        raise SeedError(f"{s.username}: the password can't be the username")
    if len(set(s.declared_programs)) != len(s.declared_programs):
        raise SeedError(f"{s.username}: a declared program is listed twice")
    for name in s.declared_programs:
        if name not in program_names():
            raise SeedError(f"{s.username}: not a program name: {name}")


def _entries(db: Session, user_id: int, s: SeedStudent, today: date) -> list[RecordEntry]:
    from app.routers.record import problems  # the API's own write rules

    rows: list[RecordEntry] = []
    seen: set[tuple[str, str]] = set()
    now = utcnow()
    for e in s.record:
        code = normalize_code(e.code)
        found = lookup_codes(db, code) if code else []
        if not found:
            raise SeedError(f"{s.username}: no course carries {e.code!r}")
        v = {"course_id": found[0].course_id, "term": e.term, "status": e.status,
             "grade": e.grade, "credits": e.credits, "at_uw": e.at_uw}
        if fields := problems(db, v, today):
            raise SeedError(f"{s.username}: {e.code} {e.term}: {fields}")
        if (v["course_id"], e.term) in seen:
            raise SeedError(f"{s.username}: {e.code} is listed twice for {e.term}")
        seen.add((v["course_id"], e.term))
        rows.append(RecordEntry(user_id=user_id, created_at=now, updated_at=now,
                                **{**v, "credits": Decimal(str(e.credits))}))
    return rows


def seed(db: Session, path: Path = SEED_FILE, today: date | None = None) -> dict[str, int]:
    """Creates or resets every demo student in one transaction. Returns counts for the log."""
    today = today or date.today()
    data = read_seed(path)
    names = [s.username for s in data.students]
    if len(set(names)) != len(names):
        raise SeedError(f"{path.name}: a username is listed twice")
    counts = {"created": 0, "reset": 0}
    try:
        for s in data.students:
            _check_student(s, data.password)
            user = get_by_username(db, s.username)
            if user is None:
                user = User(username=s.username, role="student", is_demo=True,
                            created_at=utcnow(), password_hash="", declared_programs=[])
                db.add(user)
                db.flush()
                counts["created"] += 1
            elif not user.is_demo or user.role != "student":
                # Never take over a real account that happens to have a demo username.
                raise SeedError(f"{s.username}: an account with this name exists and is not a "
                                "demo student")
            else:
                counts["reset"] += 1
            user.password_hash = hash_password(data.password)
            user.declared_programs = list(s.declared_programs)
            db.execute(delete(RecordEntry).where(RecordEntry.user_id == user.id))
            db.execute(delete(Plan).where(Plan.user_id == user.id))  # entries cascade
            db.add_all(_entries(db, user.id, s, today))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return counts


def demo_usernames(db: Session) -> list[str]:
    return list(db.execute(select(User.username).where(User.is_demo.is_(True))
                           .order_by(User.username)).scalars())


def _main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if argv != ["seed"]:
        print("usage: python -m app.demo seed", file=sys.stderr)
        return 2
    from app.db import get_session

    db = next(get_session())
    try:
        counts = seed(db)
        log.info("demo seed: created %(created)d, reset %(reset)d", counts)
    except SeedError as exc:
        print(f"demo seed failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
