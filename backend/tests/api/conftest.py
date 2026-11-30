"""Fixtures for the API tests: MySQL with illustrative courses and rule documents, two synthetic
students and an admin, and today fixed at 2026-11-29 (current term 1272, Fall 2026)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import rules_store as rs
from app.db import get_engine
from app.main import create_app
from app.student import get_today
from course_import.load import run_load
from tests.audit_engine.test_validate import SOURCE, good
from tests.auth.conftest import (  # noqa: F401  (fixtures)
    PASSWORD,
    WEB,
    database,
    make_admin,
    needs_mysql,
    settings,
)
from tests.course_import.fakes import NOW, data_dir
from tests.course_import.test_catalog import good_course, snap

TODAY = date(2026, 11, 29)
SLUG = "illustrative"

COURSES = [
    good_course("900577", "COMP SCI 577", requisites_text="COMP SCI 400"),
    good_course("900520", "COMP SCI 520"),
    good_course("900400", "COMP SCI 400"),
    good_course("900540", "COMP SCI 540", credits_min=1, credits_max=3),
    good_course("900390", "COMP SCI 390", repeatable=True),
    good_course("900300", "COMP SCI 300", active=False),
]


def wipe() -> None:
    with get_engine().begin() as c:
        c.execute(text("UPDATE programs SET published_version_id = NULL"))
        c.execute(text("UPDATE rule_imports SET draft_version_id = NULL"))
        for t in ("plan_entries", "plans", "advisor_runs", "record_entries", "rule_versions",
                  "rule_imports", "programs", "sessions", "users", "course_codes", "courses"):
            c.execute(text(f"DELETE FROM {t}"))


@pytest.fixture
def world(database: None, tmp_path) -> Iterator[None]:  # noqa: F811
    wipe()
    d = data_dir(tmp_path, name="catalog")
    (d / "snapshot.json").write_text(json.dumps(snap(*COURSES)))
    run_load(get_engine(), d, now=NOW)
    with Session(get_engine()) as s:
        row = rs.create_draft(s, kind="program", program_slug=SLUG, document=good(),
                              source_text=SOURCE)
        rs.approve(s, row.id, approved_by=None, acknowledged_warnings=[])
        prereq = {"schema_version": 1, "kind": "prereq", "course": "COMP SCI 577", "nodes": [
            {"id": "p400", "parent": None, "order": 1, "type": "course", "code": "COMP SCI 400",
             "label": "COMP SCI 400", "source_quote": "COMP SCI 400", "unsure": False,
             "unsure_reason": None}]}
        row = rs.create_draft(s, kind="prereq", course_id="900577", document=prereq,
                              source_text="COMP SCI 400")
        rs.approve(s, row.id, approved_by=None, acknowledged_warnings=[])
    yield
    wipe()


def client() -> TestClient:
    app = create_app(settings(), startup=None)
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


@dataclass
class People:
    a: TestClient
    b: TestClient
    admin: TestClient


@pytest.fixture
def people(world: None) -> Iterator[People]:
    make_admin("synthetic_admin")
    with client() as a, client() as b, client() as admin:
        for c, name in ((a, "synthetic_a"), (b, "synthetic_b")):
            assert c.post("/api/auth/signup", headers=WEB,
                          json={"username": name, "password": PASSWORD}).status_code == 201
        assert admin.post("/api/auth/signin", headers=WEB, json={
            "username": "synthetic_admin", "password": PASSWORD + "-admin"}).status_code == 200
        yield People(a=a, b=b, admin=admin)


def add(c: TestClient, course_id: str, term: str = "1264", status: str = "completed",
        grade: str | None = "B", credits: float = 3, at_uw: bool = True):
    return c.post("/api/record", headers=WEB, json={
        "course_id": course_id, "term": term, "status": status, "grade": grade,
        "credits": credits, "at_uw": at_uw})


def plan_body(name: str = "Illustrative plan", entries=None, **extra) -> dict:
    return {"name": name, "programs": [SLUG],
            "entries": entries if entries is not None else [
                {"course_id": "900577", "term": "1274", "credits": 3}], **extra}
