"""Term codes, codes, snapshot validation and import isolation (docs/spec.md, Course data import →
Import tests). Course data here is illustrative."""

from __future__ import annotations

import copy
import json
import subprocess
import sys

import pytest
from pydantic import ValidationError

from catalog.codes import codes_in_text, normalize_code, normalize_query
from catalog.snapshot import Snapshot, to_json
from catalog.terms import format_term, make_term, parse_term

# --- Term codes -----------------------------------------------------------------------------


@pytest.mark.parametrize(("code", "text"), [("1272", "Fall 2026"), ("1274", "Spring 2027"),
                                            ("1276", "Summer 2027"), ("0902", "Fall 1989")])
def test_term_codes(code, text):
    assert format_term(code) == text
    season, year = parse_term(code)
    assert make_term(season, year) == code


def test_make_term_pads_to_four_digits():
    assert make_term("Fall", 1989) == "0902"


@pytest.mark.parametrize("bad", ["1279", "127", "12a2", "", "12722"])
def test_bad_term_codes_raise(bad):
    with pytest.raises(ValueError):
        parse_term(bad)


# --- Codes ----------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["cs577", "CS 577", " comp  sci 577 ", "COMP SCI 577"])
def test_normalize_code(text):
    assert normalize_code(text) == "COMP SCI 577"


def test_normalize_code_rejects_non_codes():
    assert normalize_code("hello") is None
    assert normalize_code("stats311") == "STAT 311"


@pytest.mark.parametrize(("text", "query"), [("cs", "COMP SCI"), ("intro cs", "INTRO CS"),
                                             ("cs577", "COMP SCI 577"), ("algorithms",
                                                                         "ALGORITHMS")])
def test_normalize_query(text, query):
    assert normalize_query(text) == query


# --- Snapshot validation --------------------------------------------------------------------


def good_course(course_id: str = "900001", code: str = "COMP SCI 400", **over) -> dict:
    subject, _, number = code.rpartition(" ")
    c = {"course_id": course_id,
         "codes": [{"code": code, "subject_short": subject, "catalog_number": number,
                    "is_primary": True}],
         "title": "Illustrative course", "credits_min": 3, "credits_max": 3,
         "description": None, "requisites_text": None, "typically_offered": None,
         "breadths": [], "level": None, "gen_ed": None, "ls_credit": None, "repeatable": False,
         "last_taught_term": "1272", "source_term": "1274", "active": True,
         "fetched_at": "2026-11-20T18:04:11Z"}
    c.update(over)
    return c


def snap(*courses: dict, source: str = "enroll") -> dict:
    return {"schema_version": 1, "source": source, "fetched_at": None, "subjects": {},
            "courses": list(courses)}


def test_a_good_snapshot_validates():
    Snapshot.model_validate(snap(good_course(), good_course("900002", "MATH 340")))


def _two_codes(c: dict) -> dict:
    c = copy.deepcopy(c)
    c["codes"].append({"code": "MATH 400", "subject_short": "MATH", "catalog_number": "400",
                       "is_primary": True})
    return c


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        ({**snap(good_course()), "schema_version": 2}, "schema_version"),
        (snap(good_course(), source="manual"), "manual id"),
        (snap(good_course("12345")), "enroll id"),
        (snap(good_course(), good_course(code="MATH 340")), "duplicate course_id"),
        (snap(good_course(codes=[])), "no codes"),
        (snap(_two_codes(good_course())), "two primaries"),
        (snap(good_course(code="comp sci 400")), "code pattern"),
        (snap(good_course(credits_min=4, credits_max=3)), "min > max"),
        (snap(good_course(credits_min=0, credits_max=0)), "max 0"),
        (snap(good_course(credits_max=1.25)), "two decimals"),
        (snap(good_course(credits_max=True)), "boolean credits"),
        (snap(good_course(credits_max=100)), "over 99.9"),
        (snap(good_course(title="x" * 201)), "title cap"),
        (snap(good_course(description="x" * 4001)), "description cap"),
        (snap(good_course(source_term="1273")), "bad term"),
        (snap(good_course(), good_course("900002")), "code in two active courses"),
    ],
)
def test_each_validation_rule_has_a_failing_fixture(bad, why):
    with pytest.raises(ValidationError):
        Snapshot.model_validate(bad)


def test_same_code_on_an_inactive_course_is_allowed():
    Snapshot.model_validate(snap(good_course(), good_course("900002", active=False)))


def test_manual_ids_name_the_primary_code():
    Snapshot.model_validate(snap(good_course("manual:COMP SCI 400", source_term=None),
                                 source="manual"))


def test_snapshot_text_is_stable():
    s = Snapshot.model_validate(snap(
        good_course("900002", "MATH 340", credits_min=1, credits_max=1.5), good_course()))
    text = to_json(s)
    assert text.endswith("}\n") and not text.endswith("\n\n")
    data = json.loads(text)
    assert [c["course_id"] for c in data["courses"]] == ["900001", "900002"]
    assert list(data["courses"][0]) == list(good_course())  # keys in the spec's order
    assert '"credits_min": 3,' in text and '"credits_max": 1.5,' in text


# --- Import isolation -----------------------------------------------------------------------


@pytest.mark.parametrize("module", ["catalog", "catalog.codes", "catalog.terms",
                                    "catalog.snapshot", "course_import", "course_import.load",
                                    "app.courses"])
def test_import_isolation(module):
    code = (f"import sys, {module}\n"
            "bad = [m for m in ('course_import.client', 'course_import.fetch', "
            "'course_import.guide') if m in sys.modules]\nassert not bad, bad\n")
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize(("text", "codes"), [
    ("COMP SCI 367 or 400", {"COMP SCI 367", "COMP SCI 400"}),
    ("STAT/MATH 309 and (E C E/COMP SCI 252)", {"STAT 309", "MATH 309", "E C E 252",
                                                 "COMP SCI 252"}),
    ("M E/COMP SCI/E C E 532 or SOC/C&E SOC 360", {"M E 532", "COMP SCI 532", "E C E 532",
                                                    "SOC 360", "C&E SOC 360"}),
    ("M E 424 prior to Fall 2026", {"M E 424"}),
    ("Satisfied QR-A and (COMP SCI 200, 220)", {"COMP SCI 200", "COMP SCI 220"}),
    ("graduate/professional standing", set()),
])
def test_codes_in_text(text, codes):
    assert codes_in_text(text) == codes
