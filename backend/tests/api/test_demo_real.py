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


def test_review_screen_shows_only_demo_students_under_the_draft(seeded: None) -> None:
    from app.models import RuleVersion
    from tests.auth.conftest import PASSWORD, WEB, make_admin

    from .conftest import client

    make_admin("synthetic_admin")
    with client() as real, client() as admin:
        assert real.post("/api/auth/signup", headers=WEB, json={
            "username": "synthetic_real", "password": PASSWORD}).status_code == 201
        assert admin.post("/api/auth/signin", headers=WEB, json={
            "username": "synthetic_admin", "password": PASSWORD + "-admin"}).status_code == 200
        with Session(get_engine()) as s:
            version_id = s.scalars(select(RuleVersion.id).where(
                RuleVersion.program_slug == "cs-bs", RuleVersion.status == "published")).one()
        body = admin.get(f"/api/admin/rule-versions/{version_id}").json()
    demos = {d["username"]: (d["status"], d["x_of_y"]) for d in body["demo_audits"]}
    assert list(demos) == ["demo_cs_data", "demo_cs_early", "demo_cs_mid", "demo_cs_senior",
                           "demo_explorer"]
    assert demos["demo_cs_senior"] == ("needs_review", {"x": 8, "y": 9})
    assert demos["demo_explorer"] == ("not_yet", {"x": 6, "y": 9})


def test_demo_discovery_matches_the_hand_worked_fixture(seeded: None) -> None:
    """Acceptance criteria → Program discovery, through the API as each demo student."""
    from app.users import demo_password
    from tests.auth.conftest import WEB

    from .conftest import client

    want = json.loads((Path(__file__).parent / "fixtures/demo_discovery.json").read_text())
    for username, expected in want["students"].items():
        with client() as c:
            assert c.post("/api/auth/signin", headers=WEB, json={
                "username": username, "password": demo_password()}).status_code == 200
            body = c.get("/api/discovery").json()
        cards = [{"slug": x["slug"], "x": x["x_of_y"]["x"], "y": x["x_of_y"]["y"],
                  "courses_remaining": x["courses_remaining"], "catalog_year": x["catalog_year"]}
                 for x in body["cards"]]
        assert cards == expected["cards"], username
        assert body["hidden"] == expected["hidden"], username


def test_related_view_shows_every_eligible_program(seeded: None) -> None:
    """Program rules → Discovery, the related view: 0 of Y and 1 of 5 are cards; declared is not."""
    with Session(get_engine()) as s:
        senior = _user(s, "demo_cs_senior")
        close = student.discovery(s, senior)
        related = student.discovery(s, senior, related=True)
    assert close.cards == []
    got = {c.slug: (c.x_of_y.x, c.x_of_y.y) for c in related.cards}
    assert set(got) == {"stat-cert", "ds-cert", "math-cert"}
    assert got["stat-cert"] == (1, 5)
    xs = [c.x_of_y.x / c.x_of_y.y for c in related.cards]
    assert xs == sorted(xs, reverse=True)
