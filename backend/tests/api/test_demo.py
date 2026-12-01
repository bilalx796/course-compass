"""Demo students and GET /api/demo-accounts (docs/spec.md, Data model → Seed data; API row for
/api/demo-accounts). Every account and record here is synthetic; courses are the illustrative
fixtures from conftest.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import demo
from app.db import get_engine
from app.models import Plan, RecordEntry, User
from app.users import USERNAME, demo_password, password_problem

from .conftest import PASSWORD, TODAY, WEB, client, needs_mysql

DEMO_PASSWORD = "synthetic-demo-pass"


def seed_file(tmp_path: Path, students: list[dict] | None = None) -> Path:
    path = tmp_path / "demo_students.json"
    path.write_text(json.dumps({"password": DEMO_PASSWORD, "students": students if students
                                is not None else [
        {"username": "demo_one", "declared_programs": ["Computer Sciences major"], "record": [
            {"code": "cs 400", "term": "1264", "status": "completed", "grade": "B",
             "credits": 3, "at_uw": True},
            {"code": "COMP SCI 577", "term": "1272", "status": "in_progress", "grade": None,
             "credits": 3, "at_uw": True}]},
        {"username": "demo_two", "declared_programs": [], "record": []}]}))
    return path


def run_seed(path: Path) -> dict[str, int]:
    with Session(get_engine()) as s:
        return demo.seed(s, path, today=TODAY)


def counts() -> tuple[int, int, int]:
    with Session(get_engine()) as s:
        return (s.scalar(select(func.count()).select_from(User)) or 0,
                s.scalar(select(func.count()).select_from(RecordEntry)) or 0,
                s.scalar(select(func.count()).select_from(Plan)) or 0)


# --- the committed seed file (no database) ------------------------------------------------


def test_committed_seed_file_is_valid() -> None:
    data = demo.read_seed()
    names = [s.username for s in data.students]
    assert names and len(set(names)) == len(names)
    assert all(USERNAME.match(n) for n in names)
    assert demo_password() == data.password


def test_create_admin_never_accepts_the_demo_password() -> None:
    assert password_problem(demo_password(), "some_admin", min_length=12) is not None


# --- seeding --------------------------------------------------------------------------------


@needs_mysql
def test_seed_creates_demo_students(world: None, tmp_path: Path) -> None:
    assert run_seed(seed_file(tmp_path)) == {"created": 2, "reset": 0}
    with client() as c:
        r = c.post("/api/auth/signin", headers=WEB,
                   json={"username": "demo_one", "password": DEMO_PASSWORD})
        assert r.status_code == 200
        assert r.json()["is_demo"] is True
        assert r.json()["declared_programs"] == ["Computer Sciences major"]
        record = c.get("/api/record").json()["entries"]
        assert [(e["code"], e["term"]) for e in record] == [("COMP SCI 400", "1264"),
                                                             ("COMP SCI 577", "1272")]


@needs_mysql
def test_seed_replaces_visitor_changes(world: None, tmp_path: Path) -> None:
    path = seed_file(tmp_path)
    run_seed(path)
    with client() as c:
        c.post("/api/auth/signin", headers=WEB,
               json={"username": "demo_two", "password": DEMO_PASSWORD})
        assert c.post("/api/record", headers=WEB, json={
            "course_id": "900520", "term": "1264", "status": "completed", "grade": "A",
            "credits": 3, "at_uw": True}).status_code == 201
        assert c.put("/api/me/declared-programs", headers=WEB,
                     json={"names": ["Mathematics major"]}).status_code == 200
        assert c.post("/api/plans", headers=WEB, json={
            "name": "Visitor plan", "programs": ["illustrative"], "entries": [
                {"course_id": "900577", "term": "1274", "credits": 3}]}).status_code == 201
    assert run_seed(path) == {"created": 0, "reset": 2}
    with Session(get_engine()) as s:
        two = s.scalars(select(User).where(User.username == "demo_two")).one()
        assert two.declared_programs == []
        assert s.scalar(select(func.count()).select_from(RecordEntry)
                        .where(RecordEntry.user_id == two.id)) == 0
        assert s.scalar(select(func.count()).select_from(Plan)
                        .where(Plan.user_id == two.id)) == 0


@pytest.mark.parametrize("bad", [
    {"code": "COMP SCI 999", "term": "1264", "status": "completed", "grade": "B", "credits": 3,
     "at_uw": True},                                                      # no such course
    {"code": "COMP SCI 400", "term": "1282", "status": "completed", "grade": "B", "credits": 3,
     "at_uw": True},                                                      # future term
    {"code": "COMP SCI 400", "term": "1264", "status": "completed", "grade": None, "credits": 3,
     "at_uw": True},                                                      # completed, no grade
])
@needs_mysql
def test_bad_record_stops_the_seed_and_changes_nothing(world: None, tmp_path: Path,
                                                       bad: dict) -> None:
    students = [{"username": "demo_ok", "declared_programs": [], "record": []},
                {"username": "demo_bad", "declared_programs": [], "record": [bad]}]
    with pytest.raises(demo.SeedError):
        run_seed(seed_file(tmp_path, students))
    assert counts() == (0, 0, 0)


@needs_mysql
def test_seed_never_takes_over_a_real_account(world: None, tmp_path: Path) -> None:
    with client() as c:
        assert c.post("/api/auth/signup", headers=WEB,
                      json={"username": "demo_one", "password": PASSWORD}).status_code == 201
    with pytest.raises(demo.SeedError, match="not a demo student"):
        run_seed(seed_file(tmp_path))
    with client() as c:
        assert c.post("/api/auth/signin", headers=WEB,
                      json={"username": "demo_one", "password": PASSWORD}).status_code == 200


@needs_mysql
def test_seed_rejects_an_unknown_program(world: None, tmp_path: Path) -> None:
    students = [{"username": "demo_one", "declared_programs": ["Not a program"], "record": []}]
    with pytest.raises(demo.SeedError, match="not a program name"):
        run_seed(seed_file(tmp_path, students))


# --- GET /api/demo-accounts -----------------------------------------------------------------


@needs_mysql
def test_demo_accounts_is_anonymous_and_lists_only_demo_students(world: None,
                                                                 tmp_path: Path) -> None:
    run_seed(seed_file(tmp_path))
    with client() as c:
        assert c.post("/api/auth/signup", headers=WEB,
                      json={"username": "real_student", "password": PASSWORD}).status_code == 201
    with client() as anon:
        r = anon.get("/api/demo-accounts")
    assert r.status_code == 200
    assert r.json() == {"password": demo_password(),
                        "accounts": [{"username": "demo_one"}, {"username": "demo_two"}]}
