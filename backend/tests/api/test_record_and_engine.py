"""Record and engine endpoints (docs/spec.md, API → Record, Engine; Data model → Record entries;
Access tests "Cross-user"; Engine tests "Engine shows no model output", the byte-for-byte half).
Students, courses and rules are synthetic or illustrative."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app import student
from app.db import get_engine
from app.models import User
from app.routers.engine import with_titles
from tests.audit_engine.test_validate import good

from .conftest import SLUG, WEB, add, needs_mysql

pytestmark = needs_mysql


# --- Record ---------------------------------------------------------------------------------


def test_add_and_list_entries(people):
    r = add(people.a, "900400", "1264")
    assert r.status_code == 201
    assert r.json() | {"id": 0} == {"id": 0, "course_id": "900400", "code": "COMP SCI 400",
                                    "title": "Illustrative course", "term": "1264",
                                    "term_name": "Spring 2026", "status": "completed",
                                    "grade": "B", "credits": 3.0, "at_uw": True}
    add(people.a, "900520", "1272", status="in_progress", grade=None)
    add(people.a, "900540", "1262", credits=2)
    body = people.a.get("/api/record").json()
    assert [e["term"] for e in body["entries"]] == ["1262", "1264", "1272"]
    assert body["credits_entered"] == {"completed": 5.0, "in_progress": 3.0}


@pytest.mark.parametrize(
    ("kw", "field"),
    [
        ({"term": "1274"}, "term"),  # after the current term (Fall 2026)
        ({"term": "1273"}, "term"),
        ({"grade": None}, "grade"),
        ({"status": "in_progress", "grade": "B"}, "grade"),
        ({"grade": "T", "at_uw": True}, "at_uw"),
        ({"credits": 4}, "credits"),
        ({"course_id": "999999"}, "course_id"),
    ],
)
def test_write_rules(people, kw, field):
    args = {"course_id": "900400", **kw}
    r = add(people.a, **args)
    assert r.status_code == 422 and field in r.json()["error"]["fields"]


def test_transfer_credit_and_variable_credits_are_accepted(people):
    assert add(people.a, "900400", grade="T", at_uw=False).status_code == 201
    assert add(people.a, "900540", credits=1.5).status_code == 201


def test_duplicate_course_and_term_is_409(people):
    add(people.a, "900400")
    assert add(people.a, "900400").status_code == 409
    assert add(people.a, "900400", "1262").status_code == 201  # a retake in another term


def test_patch_merges_and_rechecks(people):
    eid = add(people.a, "900400", "1264").json()["id"]
    add(people.a, "900400", "1262")
    r = people.a.patch(f"/api/record/{eid}", headers=WEB, json={"grade": "A"})
    assert (r.status_code, r.json()["grade"]) == (200, "A")
    assert people.a.patch(f"/api/record/{eid}", headers=WEB,
                          json={"status": "in_progress"}).status_code == 422  # grade still A
    assert people.a.patch(f"/api/record/{eid}", headers=WEB,
                          json={"status": "in_progress", "grade": None}).status_code == 200
    assert people.a.patch(f"/api/record/{eid}", headers=WEB,
                          json={"term": "1262"}).status_code == 409


def test_delete_entry(people):
    eid = add(people.a, "900400").json()["id"]
    assert people.a.delete(f"/api/record/{eid}", headers=WEB).status_code == 204
    assert people.a.get("/api/record").json()["entries"] == []


def test_cross_user_record_entry_is_404_and_unchanged(people):
    eid = add(people.b, "900400").json()["id"]
    assert people.a.patch(f"/api/record/{eid}", headers=WEB, json={"grade": "F"}
                          ).status_code == 404
    assert people.a.delete(f"/api/record/{eid}", headers=WEB).status_code == 404
    assert people.a.get("/api/record").json()["entries"] == []
    [entry] = people.b.get("/api/record").json()["entries"]
    assert (entry["id"], entry["grade"]) == (eid, "B")


# --- Engine ---------------------------------------------------------------------------------


def _user(name: str):
    s = Session(get_engine())
    return s, s.query(User).filter(User.username == name).one()


def test_programs(people):
    assert people.a.get("/api/programs").json() == [{
        "slug": SLUG, "name": "Illustrative program", "type": "major",
        "catalog_year": "2026-27", "declared_name": "Other major",
        "source_url": good()["program"]["source_url"]}]


def test_audit_is_the_engines_json_byte_for_byte(people):
    # Byte for byte apart from the catalog titles the route adds (test_audit_adds_course_titles).
    add(people.a, "900577", "1264")
    add(people.a, "900400", "1272", status="in_progress", grade=None)
    r = people.a.get(f"/api/audit/{SLUG}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/json"
    s, user = _user("synthetic_a")
    with s:
        engine = student.audit(s, user, SLUG)
        assert r.content == with_titles(s, engine).model_dump_json().encode()
        assert all(n.title is None for n in engine.requirements)  # the engine never sets it
    body = r.json()
    assert {n["id"]: n["status"] for n in body["requirements"]}["theory"] == "satisfied"
    assert people.a.get("/api/audit/no-such-program").status_code == 404


def test_audit_adds_course_titles(people):
    """Every course row gets its active catalog course's title; other rows keep null."""
    rows = people.a.get(f"/api/audit/{SLUG}").json()["requirements"]
    courses = [n for n in rows if n["kind"] == "course"]
    assert courses and all(n["code"] and n["title"] == "Illustrative course" for n in courses)
    assert all(n["code"] is None and n["title"] is None for n in rows if n["kind"] != "course")


def test_discovery_is_the_engines_json(people):
    add(people.a, "900577", "1264")
    r = people.a.get("/api/discovery")
    s, user = _user("synthetic_a")
    with s:
        assert r.content == student.discovery(s, user).model_dump_json().encode()


def test_declared_program_is_not_a_discovery_card(people):
    people.a.put("/api/me/declared-programs", headers=WEB, json={"names": ["Other major"]})
    add(people.a, "900577", "1264")
    assert people.a.get("/api/discovery").json()["cards"] == []


def test_prereqs(people):
    q = {"course_id": "900577", "term": "1274"}
    assert people.a.get("/api/prereqs", params=q).json()["result"] == "not_met"
    add(people.a, "900400", "1264")
    r = people.a.get("/api/prereqs", params=q)
    assert r.json()["result"] == "met"
    s, user = _user("synthetic_a")
    with s:
        assert r.content == student.prereqs(s, user, "900577", "1274").model_dump_json().encode()
    none = people.a.get("/api/prereqs", params={"course_id": "900520", "term": "1274"}).json()
    assert none["result"] == "none_listed"
    assert people.a.get("/api/prereqs", params={"course_id": "900577", "term": "12x4"}
                        ).status_code == 422
    assert people.a.get("/api/prereqs", params={"course_id": "999999", "term": "1274"}
                        ).status_code == 404
