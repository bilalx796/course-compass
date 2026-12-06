"""Paste courses: `POST /api/record/parse` and `POST /api/record/batch` (docs/spec.md, API → Paste
courses; API tests "Paste courses: parse" and "Paste courses: batch"). The pasted text is a
synthetic sample in the Student Center *View grades* layout; courses are illustrative."""

from __future__ import annotations

from .conftest import WEB, add, needs_mysql

pytestmark = needs_mysql

# One value per line: code, credits, "Graded", grade, grade points. COMP SCI 400 has no grade
# line, and the unknown ROOM 101 below it carries one that must not be given to COMP SCI 400.
VIEW_GRADES = "\n".join([
    "COMP SCI 577\t", "3.00", "Graded", "AB", "10.500", " ",
    "COMP SCI 400\t", "3.00", "Graded", " ",
    "ROOM 101\t", "3.00", "Graded", "A", "12.000", " ",
    "COMP SCI 540\t", "3.00", "Graded", "C", "6.000",
])


def parse(c, text: str):
    return c.post("/api/record/parse", headers=WEB, json={"text": text})


def entry(course_id: str = "900400", term: str = "1264", **kw) -> dict:
    return {"course_id": course_id, "term": term, "status": "completed", "grade": "B",
            "credits": 3, "at_uw": True, **kw}


def batch(c, entries):
    return c.post("/api/record/batch", headers=WEB, json={"entries": entries})


# --- parse ----------------------------------------------------------------------------------


def test_view_grades_layout_reads_each_grade(people):
    body = parse(people.a, VIEW_GRADES).json()
    assert [(c["code"], c["grade"]) for c in body["courses"]] == [
        ("COMP SCI 577", "AB"), ("COMP SCI 400", None), ("COMP SCI 540", "C")]
    assert body["unknown"] == ["ROOM 101"] and body["truncated"] is False
    first = body["courses"][2]
    assert first == {"code": "COMP SCI 540", "course_id": "900540", "title": "Illustrative course",
                     "credits_min": 1.0, "credits_max": 3.0, "active": True, "grade": "C",
                     "in_record": False}


def test_one_line_samples(people):
    text = "\n".join([
        "COMP SCI 400 Programming I 3.00 A",
        "cs520",
        "E C E/COMP SCI 577",
        "ROOM 101",
        "COMP SCI 400 Programming I 3.00 A",
        "COMP SCI 577 Programming I",
        "CS 400, CS 520",
        "Fall 2025 page 3.00",
    ])
    body = parse(people.a, text).json()
    assert [(c["code"], c["grade"]) for c in body["courses"]] == [
        ("COMP SCI 400", "A"), ("COMP SCI 520", None), ("COMP SCI 577", None),
        ("COMP SCI 400", "A"), ("COMP SCI 577", None),  # "I" is never read as a grade
        ("COMP SCI 400", None), ("COMP SCI 520", None)]  # two courses on a line: no grade
    assert body["unknown"] == ["ROOM 101"]


def test_inactive_course_and_in_record(people):
    add(people.a, "900400")
    body = parse(people.a, "CS300 and COMP SCI 400").json()
    assert [(c["code"], c["active"], c["in_record"]) for c in body["courses"]] == [
        ("COMP SCI 300", False, False), ("COMP SCI 400", True, True)]


def test_unknown_keeps_a_known_subject(people):
    assert parse(people.a, "COMP SCI 999").json()["unknown"] == ["COMP SCI 999"]


def test_caps_and_length(people):
    body = parse(people.a, "\n".join(["COMP SCI 400"] * 61)).json()
    assert len(body["courses"]) == 60 and body["truncated"] is True
    unknown = parse(people.a, "\n".join(f"ROOM {n}" for n in range(101, 122))).json()
    assert len(unknown["unknown"]) == 20 and unknown["truncated"] is True
    r = parse(people.a, "x" * 20001)
    assert r.status_code == 422 and "text" in r.json()["error"]["fields"]
    assert parse(people.a, "").status_code == 422


def test_parse_writes_nothing(people):
    parse(people.a, VIEW_GRADES)
    assert people.a.get("/api/record").json()["entries"] == []


# --- batch ----------------------------------------------------------------------------------


def test_batch_saves_all_in_order(people):
    r = batch(people.a, [entry("900577"), entry("900520", status="in_progress", grade=None,
                                                   term="1272"), entry("900400")])
    assert r.status_code == 201
    assert [e["code"] for e in r.json()["entries"]] == [
        "COMP SCI 577", "COMP SCI 520", "COMP SCI 400"]
    assert len(people.a.get("/api/record").json()["entries"]) == 3


def test_batch_is_all_or_nothing(people):
    r = batch(people.a, [entry("900577"), entry("900520"), entry("900400", grade=None)])
    assert r.status_code == 422 and r.json()["error"]["fields"] == {
        "2.grade": "A completed course needs a grade."}
    r = batch(people.a, [entry("900577"), entry("900520", status="done")])
    assert r.status_code == 422 and list(r.json()["error"]["fields"]) == ["1.status"]
    assert people.a.get("/api/record").json()["entries"] == []


def test_batch_duplicates_are_422_on_term(people):
    add(people.a, "900400")
    r = batch(people.a, [entry("900577"), entry("900400")])
    assert r.status_code == 422 and r.json()["error"]["fields"] == {
        "1.term": "Already on your record for this term."}
    r = batch(people.a, [entry("900577"), entry("900577")])
    assert r.status_code == 422 and list(r.json()["error"]["fields"]) == ["1.term"]
    assert batch(people.a, [entry("900577"), entry("900577", term="1262")]).status_code == 201


def test_batch_list_limits(people):
    for entries in ([], [entry("900400", term=t) for t in ["1264"] * 61], "nope"):
        r = batch(people.a, entries)
        assert r.status_code == 422 and list(r.json()["error"]["fields"]) == ["entries"]
