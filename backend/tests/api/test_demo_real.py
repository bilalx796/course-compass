"""The committed seed files together, as start-up runs them (docs/spec.md, Data model → Seed data):
the real course snapshot, the CS BS rule file and the demo students. Demo students are synthetic;
the CS ones reuse the hand-checked fixture students in tests/audit_engine/fixtures."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import demo, student
from app import rules_store as rs
from app.db import get_engine
from app.models import User
from course_import.load import run_load

from .conftest import database, needs_mysql, wipe  # noqa: F401  (fixture)

pytestmark = needs_mysql
FIXTURES = Path(__file__).resolve().parents[1] / "audit_engine/fixtures/cs_bs_students.json"
DEMO_OF = {"demo_cs_early": "early", "demo_cs_mid": "mid", "demo_cs_senior": "done"}


@pytest.fixture
def seeded(database: None) -> Iterator[None]:  # noqa: F811
    wipe()
    run_load(get_engine())
    with Session(get_engine()) as s:
        rs.seed(s)
        demo.seed(s, today=date(2026, 11, 30))
    yield
    wipe()


def _user(s: Session, name: str) -> User:
    return s.scalars(select(User).where(User.username == name)).one()


def test_cs_demo_students_match_the_fixture_students(seeded: None) -> None:
    expected = {x["name"]: x["expected"] for x in json.loads(FIXTURES.read_text())["students"]}
    with Session(get_engine()) as s:
        for username, fixture in DEMO_OF.items():
            a = student.audit(s, _user(s, username), "cs-bs")
            want = expected[fixture]
            assert a is not None
            assert (a.status, a.x_of_y.x, a.courses_remaining) == \
                (want["status"], want["x"], want["courses_remaining"]), username
            assert {n.id: n.status for n in a.requirements if n.parent is None} == \
                want["requirements"], username


def test_the_explorer_sees_the_cs_bs_in_discovery(seeded: None) -> None:
    with Session(get_engine()) as s:
        explorer = _user(s, "demo_explorer")
        assert student.declared_slugs(s, explorer) == []
        cards = {c.slug: c for c in student.discovery(s, explorer).cards}
    assert "cs-bs" in cards
    assert cards["cs-bs"].x_of_y.x / cards["cs-bs"].x_of_y.y >= 0.60
