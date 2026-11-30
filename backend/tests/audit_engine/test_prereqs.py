"""Engine tests for check_prereqs (docs/spec.md, Program rules → Prerequisites; Engine tests row
"Prerequisites"). All documents are illustrative (see helpers.py)."""

from __future__ import annotations

import pytest

from audit_engine import check_prereqs
from audit_engine.models import PublishedRules

from .helpers import all_of, catalog, course, entry, facts, manual, n_of

CAT = catalog(
    facts("c577", "COMP SCI 577", has_requisites=True),
    facts("c240", "COMP SCI 240", "MATH 240"),
    facts("c400", "COMP SCI 400"),
    facts("c300", "COMP SCI 300"),  # no requisites text
    facts("c520", "COMP SCI 520", has_requisites=True),
)
T = "1274"  # COMP SCI 577 is planned in this term


def prereq(*nodes: dict) -> PublishedRules:
    return PublishedRules.model_validate({"document": {
        "schema_version": 1, "kind": "prereq", "course": "COMP SCI 577", "nodes": list(nodes),
    }, "version": 1})


ONE = prereq(course("p240", "COMP SCI 240"))
CONCURRENT = prereq(course("p240", "COMP SCI 240", allow_concurrent=True))


def check(rules, record, course_id="c577"):
    return check_prereqs(rules, course_id, T, list(record), CAT)


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        ([entry("c240", "B", "1272")], "met"),
        ([entry("c240", None, "1272", status="planned")], "met_if_planned"),
        ([entry("c240", None, "1272", status="in_progress")], "met_if_planned"),
        ([entry("c240", None, T, status="planned")], "not_met"),  # same term, no concurrency
        ([entry("c240", "B", "1276")], "not_met"),  # after T
        ([entry("c240", "I", "1272")], "needs_review"),
        ([entry("c240", "F", "1272")], "not_met"),
        ([], "not_met"),
    ],
)
def test_prerequisite_timing_and_grades(record, expected):
    assert check(ONE, record).result == expected


def test_allow_concurrent_counts_the_same_term():
    assert check(CONCURRENT, [entry("c240", None, T, status="planned")]).result == \
        "met_if_planned"
    assert check(CONCURRENT, [entry("c240", "B", T)]).result == "met"  # completed in T, in C


def test_cross_listed_code_matches():
    rules = prereq(course("p240", "MATH 240"))
    assert check(rules, [entry("c240", "B", "1272")]).result == "met"


def test_min_grade_and_planned_courses_assumed_to_meet_it():
    rules = prereq(course("p240", "COMP SCI 240", min_grade="C"))
    assert check(rules, [entry("c240", "D", "1272")]).result == "not_met"
    assert check(rules, [entry("c240", None, "1272", status="planned")]).result == \
        "met_if_planned"


def test_manual_needs_review_but_assume_unmet_is_not_met():
    either = prereq(n_of("any", 1), course("p240", "COMP SCI 240", "any"),
                    manual("grad", "any", order=2, text="Graduate/professional standing"))
    plain = prereq(n_of("any", 1), course("p240", "COMP SCI 240", "any"),
                   manual("consent", "any", order=2, text="Consent of instructor"))
    assert check(plain, []).result == "needs_review"
    assert check(plain, []).note == ""
    grad = prereq(n_of("any", 1), course("p240", "COMP SCI 240", "any"),
                  manual("grad", "any", order=2, text="Graduate/professional standing",
                         assume_unmet=True))
    r = check(grad, [])
    assert (r.result, r.note) == ("not_met", "(alternatives such as graduate standing are not "
                                             "checked)")
    assert check(grad, [entry("c240", "B", "1272")]).result == "met"
    assert check(either, [entry("c240", "B", "1272")]).result == "met"


def test_several_roots_are_all_required():
    rules = prereq(course("p240", "COMP SCI 240"), course("p400", "COMP SCI 400", order=2))
    assert check(rules, [entry("c240", "B", "1272")]).result == "not_met"
    assert check(rules, [entry("c240", "B", "1272"), entry("c400", None, "1272")]).result == \
        "met_if_planned"


def test_unsure_is_capped_at_needs_review():
    rules = prereq(all_of("both", unsure=True), course("p240", "COMP SCI 240", "both"))
    assert check(rules, [entry("c240", "A", "1272")]).result == "needs_review"


def test_not_checked_and_none_listed():
    r = check(None, [])
    assert (r.result, r.note, r.nodes) == ("not_checked", "", [])
    r = check(None, [], course_id="c300")
    assert (r.result, r.note) == ("none_listed", "No prerequisites listed")


def test_nodes_show_status_assigned_and_missing():
    rules = prereq(course("p240", "COMP SCI 240"), course("p400", "COMP SCI 400", order=2))
    r = check(rules, [entry("c240", "B", "1272")])
    by_id = {n.id: n for n in r.nodes}
    assert by_id["p240"].status == "satisfied" and by_id["p240"].missing == []
    assert [a.term for a in by_id["p240"].assigned] == ["1272"]
    assert by_id["p400"].status == "not_yet" and by_id["p400"].missing == ["COMP SCI 400"]


def test_wrong_document_for_the_course_is_refused():
    with pytest.raises(ValueError):
        check(ONE, [], course_id="c520")  # a COMP SCI 577 document
