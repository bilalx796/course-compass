"""Users and passwords (docs/spec.md, Data model → Users and sessions; Roles → Sign-up and sign-in).

`python -m app.users create-admin <username>` creates or promotes an admin. It runs on the server
and prompts for the password; no admin password is ever stored in the repo or in CI.
"""

from __future__ import annotations

import getpass
import json
import re
import sys
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User

DATA = Path(__file__).resolve().parents[1] / "data"
USERNAME = re.compile(r"^[a-z0-9_]{3,30}$")
_hasher = PasswordHasher()  # argon2id with argon2-cffi's defaults
# Verified when a username doesn't exist, so the response time doesn't reveal which ones do.
_DUMMY_HASH = _hasher.hash("not-a-real-password-for-timing")


def utcnow() -> datetime:
    """Naive UTC, as stored in MySQL DATETIME columns."""
    return datetime.now(UTC).replace(tzinfo=None)


@lru_cache
def program_names() -> tuple[str, ...]:
    return tuple(json.loads((DATA / "program_names.json").read_text())["names"])


@lru_cache
def demo_password() -> str | None:
    """The shared, deliberately public demo password, from the seed file once it exists."""
    seeds = DATA / "seeds" / "demo_students.json"
    if not seeds.exists():
        return None
    return json.loads(seeds.read_text()).get("password")


def normalize_username(username: str) -> str:
    return username.strip().lower()


def username_problem(username: str) -> str | None:
    if not USERNAME.match(username):
        return "3–30 characters: lower-case letters, digits and _."
    return None


def password_problem(password: str, username: str, *, min_length: int = 10) -> str | None:
    if not min_length <= len(password) <= 128:
        return f"Use {min_length}–128 characters."
    if password.lower() == username.lower():
        return "The password can't be your username."
    if demo_password() is not None and password == demo_password():
        return "That password is public; choose another."
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(user: User | None, password: str) -> bool:
    """Always runs one argon2 verification, even without a user."""
    try:
        return _hasher.verify(user.password_hash if user else _DUMMY_HASH, password) and \
            user is not None
    except (VerificationError, InvalidHashError):
        return False


def get_by_username(db: Session, username: str) -> User | None:
    return db.execute(select(User).where(User.username == username)).scalar_one_or_none()


def create_admin(db: Session, username: str, password: str) -> tuple[User, bool]:
    """Creates the admin, or promotes an existing user and resets their password.

    Returns the user and whether it was created.
    """
    username = normalize_username(username)
    problem = username_problem(username) or password_problem(password, username, min_length=12)
    if problem:
        raise ValueError(problem)
    user = get_by_username(db, username)
    created = user is None
    if user is None:
        user = User(username=username, role="admin", created_at=utcnow(), declared_programs=[])
        db.add(user)
    user.role = "admin"
    user.password_hash = hash_password(password)
    db.commit()
    return user, created


def _main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "create-admin":
        print("usage: python -m app.users create-admin <username>", file=sys.stderr)
        return 2
    from app.db import get_session

    password = getpass.getpass("Admin password (at least 12 characters): ")
    if password != getpass.getpass("Again: "):
        print("The passwords don't match.", file=sys.stderr)
        return 1
    db = next(get_session())
    try:
        user, created = create_admin(db, argv[1], password)
    except ValueError as exc:
        print(f"Not created: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(f"{'Created' if created else 'Promoted'} admin {user.username!r}.")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
