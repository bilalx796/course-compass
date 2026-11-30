"""The migration against real MySQL (docs/spec.md, Data model). Runs where MySQL is reachable: the
CI service, or the docker compose database. All rows here are synthetic.
"""

import os
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from alembic import command
from app.db import db_ping, get_engine
from app.models import Base

pytestmark = pytest.mark.skipif(
    not os.environ.get("MYSQL_HOST"), reason="needs MySQL (set MYSQL_HOST)"
)

TABLES = {
    "users", "sessions", "courses", "course_codes", "programs", "rule_imports", "rule_versions",
    "advisor_runs", "record_entries", "plans", "plan_entries",
}
NOW = datetime(2026, 11, 29, 12, 0, 0)


def _alembic() -> Config:
    backend = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "alembic"))
    return cfg


@pytest.fixture(scope="module")
def migrated() -> Iterator[None]:
    deadline = time.monotonic() + 90
    while not db_ping():
        if time.monotonic() > deadline:
            pytest.fail("MySQL did not answer within 90 s")
        time.sleep(2)
    cfg = _alembic()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture
def conn(migrated: None) -> Iterator[Connection]:
    """A connection whose writes are rolled back after each test."""
    with get_engine().connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()


def _user(c: Connection, name: str = "synthetic_student") -> int:
    c.execute(text("INSERT INTO users (username, password_hash, role, created_at) "
                   "VALUES (:u, 'x', 'student', :t)"), {"u": name, "t": NOW})
    return c.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()


def _rule(c: Connection, slug: str, version: int, status: str) -> None:
    c.execute(
        text("INSERT INTO rule_versions (kind, program_slug, version, status, document, "
             "source_text, content_hash, created_at) VALUES "
             "('program', :s, :v, :st, JSON_OBJECT(), 'illustrative', REPEAT('0', 64), :t)"),
        {"s": slug, "v": version, "st": status, "t": NOW},
    )


def test_upgrade_creates_every_table(migrated: None) -> None:
    assert TABLES <= set(inspect(get_engine()).get_table_names())


def test_migration_matches_the_models(migrated: None) -> None:
    with get_engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    assert diff == []


def test_only_one_published_version_per_program(conn: Connection) -> None:
    _rule(conn, "illustrative", 1, "published")
    _rule(conn, "illustrative", 2, "draft")
    _rule(conn, "illustrative", 3, "draft")  # many drafts are fine (NULL keys)
    with pytest.raises(IntegrityError):
        _rule(conn, "illustrative", 4, "published")


def test_rule_version_needs_exactly_one_owner(conn: Connection) -> None:
    with pytest.raises(DBAPIError):  # MySQL reports a failed CHECK as OperationalError 3819
        conn.execute(text(
            "INSERT INTO rule_versions (kind, version, status, document, source_text, "
            "content_hash, created_at) VALUES ('program', 1, 'draft', JSON_OBJECT(), 'x', "
            "REPEAT('0', 64), :t)"), {"t": NOW})


def test_deleting_a_user_deletes_their_sessions(conn: Connection) -> None:
    uid = _user(conn)
    conn.execute(text("INSERT INTO sessions VALUES (REPEAT('a', 64), :u, :t, :t)"),
                 {"u": uid, "t": NOW})
    assert conn.execute(text("SELECT declared_programs, is_demo FROM users WHERE id = :u"),
                        {"u": uid}).one() == ("[]", 0)
    conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
    assert conn.execute(text("SELECT COUNT(*) FROM sessions")).scalar_one() == 0


def test_downgrade_and_upgrade_again(migrated: None) -> None:
    cfg = _alembic()
    command.downgrade(cfg, "base")
    assert not TABLES & set(inspect(get_engine()).get_table_names())
    command.upgrade(cfg, "head")
    assert TABLES <= set(inspect(get_engine()).get_table_names())
