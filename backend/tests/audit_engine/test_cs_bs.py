"""The real CS BS file (docs/spec.md, Engine tests: "CS BS file" and "Performance").

Pure: no database. Courses come from the committed snapshot; the three students are synthetic and
their expected outputs were worked out by hand (fixtures/cs_bs_students.json).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from audit_engine.audit import audit_program
from audit_engine.models import CourseFacts, PublishedRules, RecordEntry
from audit_engine.validate import validate
from catalog import DATA_DIR
from catalog.codes import subject_shorts

BACKEND = Path(__file__).resolve().parents[2]
RULES = json.loads((BACKEND / "data/rules/programs/cs-bs.json").read_text())
SNAPSHOT = json.loads((DATA_DIR / "snapshot.json").read_text())
STUDENTS = json.loads((Path(__file__).parent / "fixtures/cs_bs_students.json").read_text())
NAMES = tuple(json.loads((BACKEND / "data/program_names.json").read_text())["names"])

BY_CODE = {c["code"]: course for course in SNAPSHOT["courses"] if course["active"]
           for c in course["codes"]}
FACTS = {course["course_id"]: CourseFacts(
    course_id=course["course_id"],
    codes=sorted((c["code"] for c in course["codes"]), key=lambda x: x != next(
        c["code"] for c in course["codes"] if c["is_primary"])),
    repeatable=course["repeatable"], credits_min=course["credits_min"],
    credits_max=course["credits_max"], has_requisites=bool(course["requisites_text"]))
    for course in SNAPSHOT["courses"]}


def resolve(code: str) -> str | None:
    course = BY_CODE.get(code)
    return course["course_id"] if course else None


def record(rows: list[dict]) -> list[RecordEntry]:
    out = []
    for r in rows:
        course = BY_CODE[r["code"]]
        out.append(RecordEntry(course_id=course["course_id"], term=r["term"], status=r["status"],
                               grade=r["grade"], credits=course["credits_min"], at_uw=True))
    return out


def audit(rows: list[dict]):  # noqa: ANN201
    rec = record(rows)
    return audit_program(PublishedRules(document=RULES["document"], version=1), rec,
                         {e.course_id: FACTS[e.course_id] for e in rec},
                         ["Computer Sciences major"])


def test_the_cs_bs_file_validates_against_the_real_catalog() -> None:
    assert validate(RULES["document"], RULES["source_text"], resolve, subject_shorts(),
                    NAMES) == []
    assert RULES["document"]["program"]["catalog_year"] == "2026-27"


@pytest.mark.parametrize("student", STUDENTS["students"], ids=lambda s: s["name"])
def test_fixture_students_give_exactly_the_expected_output(student: dict) -> None:
    a = audit(student["record"])
    want = student["expected"]
    assert (a.status, a.x_of_y.x, a.x_of_y.y, a.courses_remaining) == \
        (want["status"], want["x"], want["y"], want["courses_remaining"])
    assert {n.id: n.status for n in a.requirements if n.parent is None} == want["requirements"]
    assert {c.id: c.status for c in a.constraints} == want["constraints"]


def test_performance_sixty_course_record() -> None:
    """Spec: one CS BS audit of a 60-course record ≤ 400 ms on the CI runner."""
    codes = sorted({n["code"] for n in RULES["document"]["requirements"] if n["type"] == "course"})
    extra = sorted(c for c in BY_CODE if c.startswith(("COMP SCI", "MATH", "STAT"))
                   and c not in codes)
    rows = [{"code": c, "term": "1264", "status": "completed", "grade": "B"}
            for c in (codes + extra)[:60]]
    started = time.perf_counter()
    audit(rows)
    assert time.perf_counter() - started <= 0.4
