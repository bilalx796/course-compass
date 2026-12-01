"""Every committed program rule file (docs/spec.md, Program rules → Seeded rule files; Acceptance
criteria: documents for the first four programs). Pure: courses come from the committed snapshot.

The certificate cases use synthetic students; each expectation follows from the rule it names.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from audit_engine.audit import audit_program
from audit_engine.models import PublishedRules, RecordEntry
from audit_engine.validate import validate
from catalog.codes import subject_shorts

from .test_cs_bs import BACKEND, BY_CODE, FACTS, NAMES, resolve

PROGRAMS = BACKEND / "data/rules/programs"
FILES = sorted(PROGRAMS.glob("*.json"))


def test_the_first_four_programs_have_rule_files() -> None:
    assert {f.stem for f in FILES} >= {"cs-bs", "stat-cert", "ds-cert", "math-cert"}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_rule_file_validates_and_its_hash_matches(path: Path) -> None:
    data = json.loads(path.read_text())
    assert validate(data["document"], data["source_text"], resolve, subject_shorts(),
                    NAMES) == []
    assert data["document"]["program"]["slug"] == path.stem
    assert data["document"]["program"]["catalog_year"] == "2026-27"
    from app.rules_store import content_hash

    assert data["content_hash"] == content_hash(data["document"], data["source_text"])


def audit(slug: str, rows: list[tuple[str, str]], declared: list[str] | None = None):  # noqa: ANN201
    doc = json.loads((PROGRAMS / f"{slug}.json").read_text())["document"]
    record = [RecordEntry(course_id=BY_CODE[c]["course_id"], term="1264", status="completed",
                          grade=g, credits=BY_CODE[c]["credits_min"], at_uw=True)
              for c, g in rows]
    return audit_program(PublishedRules(document=doc, version=1), record,
                         {e.course_id: FACTS[e.course_id] for e in record}, declared or [])


def test_stat_cert_complete_is_satisfied_despite_its_note() -> None:
    a = audit("stat-cert", [("STAT 240", "A"), ("STAT 303", "A"), ("STAT 333", "B"),
                            ("MATH 331", "B"), ("STAT 451", "A")])
    assert (a.status, a.x_of_y.x, a.x_of_y.y) == ("satisfied", 5, 5)
    assert [n.status for n in a.notes] == ["needs_review"] and "needs_review" in a.flags


def test_ds_cert_comp_sci_320_counts_once() -> None:
    """Footnote 1: COMP SCI 320 counts toward Foundation or Fundamental, not both."""
    a = audit("ds-cert", [("COMP SCI 320", "A"), ("STAT 240", "A"), ("L I S 461", "B"),
                          ("COMP SCI 541", "B")])
    top = {n.id: n.status for n in a.requirements if n.parent is None}
    assert top == {"programming": "satisfied", "ethics": "satisfied", "electives": "not_yet"}


def test_ds_cert_complete_and_eligibility() -> None:
    a = audit("ds-cert", [("COMP SCI 220", "A"), ("STAT 240", "A"), ("L I S 461", "B"),
                          ("STAT 340", "A"), ("COMP SCI 541", "B")])
    assert a.status == "satisfied"
    assert audit("ds-cert", [], ["Data Science major"]).eligible is False


def test_math_cert_caps_and_exclusion() -> None:
    ok = audit("math-cert", [("MATH 421", "A"), ("MATH 431", "B"), ("MATH 521", "A"),
                             ("MATH 340", "B")])
    assert ok.status == "satisfied"
    # Footnote 2: at most one Linear Algebra course, so 340 + 341 + 375 count once.
    capped = audit("math-cert", [("MATH 340", "A"), ("MATH 341", "A"), ("MATH 375", "A"),
                                 ("MATH 421", "A")])
    assert capped.status == "not_yet"
    # Footnote 1: MATH 471 is excluded.
    excluded = audit("math-cert", [("MATH 471", "A"), ("MATH 431", "A"), ("MATH 521", "A"),
                                   ("MATH 340", "A")])
    assert excluded.status == "not_yet"
    assert audit("math-cert", [], ["Mathematics major"]).eligible is False
