"""The committed prerequisite files (docs/spec.md, Program rules → Prerequisites → Coverage;
Acceptance criteria → Prerequisite checks). The expected results below follow from the official text
in the course snapshot; students are synthetic."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app import rules_store as rs
from app import student
from app.courses import lookup_code
from app.db import get_engine
from audit_engine import check_prereqs
from audit_engine.models import PublishedRules, RecordEntry
from audit_engine.validate import named_codes, validate
from catalog.codes import codes_in_text, subject_shorts
from course_import.load import run_load
from tests.api.conftest import database, needs_mysql, wipe  # noqa: F401  (fixture)
from tests.audit_engine.test_cs_bs import BY_CODE, FACTS, NAMES, resolve

FILES = sorted((rs.RULES_DIR / "prereqs").glob("*.json"))
CS_BS = json.loads((rs.RULES_DIR / "programs/cs-bs.json").read_text())["document"]
# Courses named here can't satisfy the prerequisite by being taken.
NOT_A_WAY_IN = re.compile(r"Not open to [^.]*|MATH 211 or (?:MATH )?213 does not fulfill[^.]*"
                          r"|placement in(?:to)? [A-Z ]+ \d{3}|placed out of MATH \d{3}")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_prereq_file_matches_the_official_text(path: Path) -> None:
    data = json.loads(path.read_text())
    doc, text = data["document"], data["source_text"]
    course = BY_CODE[doc["course"]]
    assert path.stem == doc["course"].replace(" ", "_")
    assert text == course["requisites_text"], "the catalog text changed: draft this file again"
    assert data["content_hash"] == rs.content_hash(doc, text)
    assert validate(doc, text, resolve, subject_shorts(), NAMES) == []

    def key(code: str) -> str:
        return BY_CODE[code]["course_id"] if code in BY_CODE else code

    in_text = {key(c) for c in codes_in_text(NOT_A_WAY_IN.sub("", text))}
    used = {key(n["code"]) for n in doc["nodes"] if n["type"] == "course"}
    notices = {n["text"].split(" (not in ")[0] for n in doc["nodes"]
               if n["type"] == "manual" and " (not in " in n["text"]}
    assert used == {k for k in in_text if k in FACTS}
    missing = {k for k in in_text if k not in FACTS}
    assert notices <= missing
    # A cross-listed course has one notice, so every other missing code shares its number.
    numbers = {n.rpartition(" ")[2] for n in notices}
    assert {m.rpartition(" ")[2] for m in missing} == numbers

    closed = [n for n in doc["nodes"] if n["type"] == "manual" and n["text"].startswith("Not open")]
    assert len(closed) == text.count("Not open to")
    assert all(n["parent"] is None and not n.get("assume_unmet") for n in closed)
    assert ("concur" in text) == any(n.get("allow_concurrent") for n in doc["nodes"])


def result(code: str, done: list[str], *, same_term: tuple[str, ...] = ()) -> str:
    doc = json.loads((rs.RULES_DIR / f"prereqs/{code.replace(' ', '_')}.json").read_text())
    rows = [(c, "1262", "completed", "B") for c in done] + \
        [(c, "1272", "planned", None) for c in same_term]
    record = [RecordEntry(course_id=BY_CODE[c]["course_id"], term=t, status=s, grade=g, credits=3,
                          at_uw=True) for c, t, s, g in rows]
    course_id = BY_CODE[code]["course_id"]
    return check_prereqs(PublishedRules(document=doc["document"], version=1), course_id, "1272",
                         record, FACTS).result


@pytest.mark.parametrize(("code", "done", "expected"), [
    ("COMP SCI 577", ["COMP SCI 240", "COMP SCI 400"], "met"),
    ("COMP SCI 577", ["COMP SCI 240", "COMP SCI 300"], "not_met"),  # 367 is assumed unmet
    ("COMP SCI 577", ["COMP SCI 400"], "not_met"),
    ("COMP SCI 540", ["COMP SCI 300", "MATH 340", "STAT 324"], "met"),
    ("COMP SCI 540", ["COMP SCI 300", "STAT 324"], "not_met"),
    ("COMP SCI 540", ["COMP SCI 300", "MATH 340"], "not_met"),
    ("COMP SCI 300", ["COMP SCI 200"], "needs_review"),  # "Satisfied QR-A" can't be checked
    ("COMP SCI 412", ["MATH 222", "COMP SCI 240", "COMP SCI 300"], "met"),
    ("MATH 221", ["MATH 112", "MATH 113"], "met"),
    ("MATH 221", ["MATH 112"], "needs_review"),  # placement can't be checked
    ("MATH 222", ["MATH 211"], "not_met"),  # "MATH 211 or 213 does not fulfill the requisite"
    ("MATH 340", ["MATH 222"], "needs_review"),  # "Not open to students with credit for ..."
    ("MATH 340", [], "not_met"),
])
def test_results_for_synthetic_students(code: str, done: list[str], expected: str) -> None:
    assert result(code, done) == expected


def test_concurrent_enrollment_counts_only_where_the_text_allows_it() -> None:
    assert result("STAT 333", ["STAT 324"], same_term=("STAT 303",)) == "met_if_planned"
    assert result("COMP SCI 400", [], same_term=("COMP SCI 300",)) == "not_met"


@needs_mysql
def test_cs_bs_prereq_coverage(database: None) -> None:  # noqa: F811
    wipe()
    run_load(get_engine())
    with Session(get_engine()) as s:
        rs.seed(s)
        results = {}
        for code in named_codes(PublishedRules(document=CS_BS, version=1).document):
            course = lookup_code(s, code)
            assert course is not None, code
            cid = course.course_id
            results[code] = check_prereqs(rs.published_prereq(s, cid), cid, "1272", [],
                                          student.facts(s, [cid])).result
    wipe()
    assert [c for c, r in results.items() if r == "not_checked"] == []
    assert sum(r != "none_listed" for r in results.values()) == 63 == len(FILES)
