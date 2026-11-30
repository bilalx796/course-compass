"""Tests for validate() (docs/spec.md, Program rules → Validation; Engine tests row "Validation").

One failing fixture per rule. All documents and source texts are illustrative (see helpers.py).
"""

from __future__ import annotations

import copy

import pytest

from audit_engine import validate
from audit_engine.validate import named_codes, normalize_quote

from .helpers import course, course_set, credits, from_set, gpa, manual, n_of, node

SOURCE = (
    "Illustrative program text. Take COMP SCI 577 or COMP SCI 520. "
    "Electives: 6 credits of COMP SCI courses numbered 400 through 699. "
    "A 2.000 GPA in all COMP SCI courses is required."
)
CATALOG = {"COMP SCI 577": "c577", "COMP SCI 520": "c520", "COMP SCI 400": "c400",
           "COMP SCI 300": "inactive"}
SUBJECTS = {"COMP SCI", "MATH", "STAT"}
NAMES = {"Computer Sciences major", "Statistics major", "Other major"}


def resolve(code: str):
    return CATALOG.get(code)


def q(n: dict, quote: str) -> dict:
    return {**n, "source_quote": quote}


def good() -> dict:
    return {
        "schema_version": 1, "kind": "program",
        "program": {"slug": "illustrative", "name": "Illustrative program",
                    "declared_name": "Other major", "type": "major", "catalog_year": "2026-27",
                    "source_url": "https://guide.wisc.edu/illustrative/",
                    "scope_note": "Illustrative test document."},
        "eligibility": {"not_with": ["Statistics major"]},
        "letter_grades_only": False, "max_shared_credits": None, "count_repeats_once": [],
        "course_sets": [
            q(course_set("upper", "COMP SCI 400–699", filter={
                "subjects": ["COMP SCI"], "number_min": 400, "number_max": 699}),
              "COMP SCI courses numbered 400 through 699"),
            q(course_set("all_cs", "All COMP SCI", filter={"subjects": ["COMP SCI"]}),
              "all COMP SCI courses"),
        ],
        "requirements": [
            q(n_of("theory", 1), "Take COMP SCI 577 or COMP SCI 520."),
            q(course("t577", "COMP SCI 577", "theory"), "COMP SCI 577"),
            q(course("t520", "COMP SCI 520", "theory", order=2), "COMP SCI 520"),
            q(credits("el", 6, order=2), "Electives: 6 credits"),
            q(from_set("el_set", "upper", "el"), "COMP SCI courses numbered 400 through 699"),
        ],
        "to_declare": [],
        "constraints": [q(gpa("g", "all_cs"), "A 2.000 GPA in all COMP SCI courses")],
        "notes": [],
    }


def errors(doc: dict, source: str = SOURCE) -> list[tuple[str, str, str]]:
    return [(e.check, e.where, e.message) for e in validate(doc, source, resolve, SUBJECTS,
                                                              NAMES)]


def checks(doc: dict, source: str = SOURCE) -> set[str]:
    return {e[0] for e in errors(doc, source)}


def test_a_sound_document_has_no_errors():
    assert errors(good()) == []


# --- 1. Shape -------------------------------------------------------------------------------


def test_shape_errors_name_the_field():
    doc = good()
    doc["requirements"][1]["code"] = ""
    doc["requirements"][0]["n"] = 0
    found = errors(doc)
    assert {(c, w) for c, w, _ in found} == {
        ("shape", "requirements[1].code"), ("shape", "requirements[0].n")}


def test_unknown_kind_and_extra_fields():
    assert errors({"kind": "other"}) == [("shape", "kind", 'kind must be "program" or "prereq"')]
    doc = good()
    doc["requirements"][1]["typo"] = 1
    assert checks(doc) == {"shape"}


def test_one_id_namespace_and_unique_sibling_order():
    doc = good()
    doc["constraints"][0]["id"] = "theory"
    doc["requirements"][2]["order"] = 1
    found = errors(doc)
    assert ("shape", "constraints[0].id",
            "id 'theory' is already used at requirements[0].id") in found
    assert ("shape", "requirements[0]", "order must be unique among siblings") in found


def test_unsure_needs_a_reason():
    doc = good()
    doc["requirements"][1]["unsure"] = True
    assert checks(doc) == {"shape"}


# --- 2. Tree --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "where"),
    [
        (lambda d: d["requirements"][1].update(parent="missing"), "requirements[1].parent"),
        (lambda d: d["requirements"][0].update(n=3), "requirements[0].n"),
        (lambda d: d["requirements"].append(q(n_of("empty", 1, order=3), "COMP SCI 577")),
         "requirements[5]"),
        (lambda d: d["requirements"].append(q(course("kid", "COMP SCI 400", "t577"),
                                              "COMP SCI 577")), "requirements[1]"),
        (lambda d: d["requirements"][4].update(min_courses=1), "requirements[4]"),
        (lambda d: d["requirements"][3].update(child_limits=[{"child": "t577",
                                                              "max_credits": 3}]),
         "requirements[3].child_limits[0].child"),
        (lambda d: d["requirements"][1].update(allow_concurrent=True),
         "requirements[1].allow_concurrent"),
    ],
)
def test_tree_rules(change, where):
    doc = good()
    change(doc)
    assert ("tree", where) in {(c, w) for c, w, _ in errors(doc)}


def test_tree_cycle_and_no_top_level():
    doc = good()
    doc["requirements"] = [
        q(n_of("a", 1, parent="b"), "COMP SCI 577"), q(n_of("b", 1, parent="a"), "COMP SCI 577"),
    ]
    found = {(c, m) for c, _, m in errors(doc)}
    assert ("tree", "parents form a cycle") in found
    assert ("tree", "needs at least one top-level node (parent: null)") in found


def test_from_set_outside_credits_needs_a_minimum():
    doc = good()
    doc["requirements"].append(q(from_set("bare", "upper", order=3), "Electives: 6 credits"))
    assert ("tree", "requirements[5]", "a from_set node needs min_courses or min_credits") in \
        errors(doc)


# --- 3. References --------------------------------------------------------------------------


def test_references():
    doc = good()
    doc["requirements"][4]["set"] = "nope"
    doc["course_sets"][0]["filter"]["subjects"] = ["ASTRON"]
    doc["eligibility"]["not_with"] = ["Astronomy major"]
    doc["program"]["declared_name"] = "Not a name"
    doc["course_sets"].append(q(course_set("loop", "x", union=["loop2"]), "all COMP SCI courses"))
    doc["course_sets"].append(q(course_set("loop2", "x", union=["loop"]), "all COMP SCI courses"))
    wheres = {w for c, w, _ in errors(doc) if c == "references"}
    assert {"requirements[4].set", "course_sets[0].filter.subjects[0]", "eligibility.not_with[0]",
            "program.declared_name", "course_sets[2].union"} <= wheres


def test_a_node_set_cannot_use_assigned():
    doc = good()
    doc["course_sets"].append(q(course_set("major", "x", union=["all_cs", "assigned"]),
                                "all COMP SCI courses"))
    doc["requirements"][4]["set"] = "major"
    assert ("references", "requirements[4].set", 'a node\'s course set cannot use "assigned"') \
        in errors(doc)
    ok = good()
    ok["course_sets"].append(q(course_set("major", "x", union=["all_cs", "assigned"]),
                               "all COMP SCI courses"))
    ok["constraints"][0]["set"] = "major"  # constraints may
    assert errors(ok) == []


# --- 4. Courses -----------------------------------------------------------------------------


def test_unknown_and_inactive_codes():
    doc = good()
    doc["requirements"][1]["code"] = "COMP SCI 999"
    doc["requirements"][2]["code"] = "SOC 361"
    doc["count_repeats_once"] = ["COMP SCI 300"]
    found = errors(doc)
    assert ("courses", "requirements[1].code",
            "COMP SCI 999: course not in catalog — re-run fetch") in found
    assert ("courses", "requirements[2].code", "SOC 361: course not in catalog — add it to "
            "extra_courses.json and re-run fetch") in found
    assert ("inactive_course", "count_repeats_once[0]", "COMP SCI 300: inactive course") in found


def test_only_inactive_codes_still_run_the_test_audit():
    doc = good()
    doc["count_repeats_once"] = ["COMP SCI 300"]
    assert checks(doc) == {"inactive_course"}  # seeding may publish this, with a warning


# --- 5. Quotes ------------------------------------------------------------------------------


def test_invented_quote_is_rejected():
    doc = good()
    doc["requirements"][1]["source_quote"] = "COMP SCI 577 is waived for honors students"
    assert errors(doc) == [("quotes", "requirements[1].source_quote",
                            "source_quote does not appear in the source text")]


def test_curly_quotes_dashes_and_spacing_are_accepted():
    source = SOURCE + " Students “must” finish – on time  here."
    doc = good()
    doc["notes"] = [{"id": "n1", "text": "x",
                     "source_quote": 'Students "must"  finish - on time here.'}]
    assert errors(doc, source) == []
    assert normalize_quote("A  — B") == "A - B"
    assert normalize_quote("Case") != normalize_quote("case")


def test_source_text_is_required():
    assert ("quotes", "", "source text is required") in errors(good(), "   ")


# --- 7. Supported features ------------------------------------------------------------------


def test_unsupported_features():
    doc = good()
    doc["max_shared_credits"] = 6
    doc["requirements"].append(q(node("p", "pool", order=3, set="upper"), "COMP SCI 577"))
    doc["requirements"][1]["totals_once"] = True
    doc["constraints"].append({"id": "t", "type": "totals", "label": "t", "min_courses": 7,
                               "source_quote": "COMP SCI 577", "unsure": False,
                               "unsure_reason": None})
    found = {(c, w) for c, w, _ in errors(doc)}
    assert {("supported", "max_shared_credits"), ("supported", "requirements[5]"),
            ("supported", "requirements[1].totals_once"), ("supported", "constraints[1]")} <= found


# --- 8. Test audit --------------------------------------------------------------------------


def test_test_audit_crash_is_an_error(monkeypatch):
    import audit_engine.audit

    def boom(*_a, **_k):
        raise RuntimeError("illustrative crash")

    monkeypatch.setattr(audit_engine.audit, "audit_program", boom)
    assert errors(good()) == [("test_audit", "", "the test audit crashed: illustrative crash")]


def test_test_audit_skipped_when_other_checks_fail(monkeypatch):
    import audit_engine.audit

    monkeypatch.setattr(audit_engine.audit, "audit_program", lambda *a, **k: 1 / 0)
    doc = good()
    doc["requirements"][1]["source_quote"] = "not in the text"
    assert checks(doc) == {"quotes"}


# --- Prerequisite documents -----------------------------------------------------------------

PREREQ_TEXT = "COMP SCI 400 or graduate/professional standing"


def prereq(*nodes: dict, course_code: str = "COMP SCI 577") -> dict:
    return {"schema_version": 1, "kind": "prereq", "course": course_code, "nodes": list(nodes)}


def test_prerequisite_document():
    ok = prereq(q(n_of("any", 1), "COMP SCI 400 or graduate/professional standing"),
                q(course("p400", "COMP SCI 400", "any", allow_concurrent=True), "COMP SCI 400"),
                q(manual("grad", "any", order=2, assume_unmet=True),
                  "graduate/professional standing"))
    assert errors(ok, PREREQ_TEXT) == []
    bad = copy.deepcopy(ok)
    bad["nodes"].append(q(from_set("s", "upper", order=2, min_courses=1), "COMP SCI 400"))
    bad["course"] = "COMP SCI 999"
    found = {(c, w) for c, w, _ in errors(bad, PREREQ_TEXT)}
    assert ("tree", "nodes[3]") in found and ("courses", "course") in found


def test_named_codes():
    doc = good()
    doc["course_sets"].append(q(course_set("list", "x", courses=["COMP SCI 400"]),
                                "all COMP SCI courses"))
    doc["count_repeats_once"] = ["COMP SCI 520"]
    from audit_engine.rules import ProgramDocument

    assert named_codes(ProgramDocument.model_validate(doc)) == [
        "COMP SCI 577", "COMP SCI 520", "COMP SCI 400"]
