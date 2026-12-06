"""Engine tests for course, all_of, n_of and manual nodes.

docs/spec.md, Program rules → Engine tests.

All documents are illustrative (see helpers.py).
"""

from __future__ import annotations

import random
import subprocess
import sys

import pytest
from pydantic import ValidationError

from audit_engine import UnsupportedFeature, audit_program, discover
from audit_engine.models import ProgramAudit

from .helpers import all_of, catalog, course, entry, facts, manual, n_of, node, program

CAT = catalog(
    facts("c240", "COMP SCI 240", "MATH 240"),
    facts("c520", "COMP SCI 520"),
    facts("c564", "COMP SCI 564"),
    facts("c577", "COMP SCI 577"),
    facts("old577", "COMP SCI 577"),  # inactive course that once had the code
    facts("m390", "MATH 390", repeatable=True),
)


def audit(rules, record, declared=(), cat=CAT) -> ProgramAudit:
    return audit_program(rules, list(record), cat, list(declared))


def by_id(a: ProgramAudit) -> dict:
    return {n.id: n for n in a.requirements}


# --- Statuses -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grade", "expected"),
    [("B", "satisfied"), (None, "in_progress"), ("I", "needs_review"), ("NR", "needs_review"),
     ("F", "not_yet")],
)
def test_statuses_for_one_course_node(grade, expected):
    rules = program([course("t577", "COMP SCI 577")])
    a = audit(rules, [entry("c577", grade)])
    assert a.requirements[0].status == expected
    assert a.status == expected


def test_manual_needed_vs_not_needed():
    one = program([n_of("pick", 1), course("t577", "COMP SCI 577", "pick"),
                   manual("other", "pick", order=2)])
    both = program([all_of("both"), course("t577", "COMP SCI 577", "both"),
                    manual("other", "both", order=2)])
    rec = [entry("c577")]
    assert by_id(audit(one, rec))["pick"].status == "satisfied"
    assert by_id(audit(both, rec))["both"].status == "needs_review"


def test_unsure_is_capped_at_needs_review():
    rules = program([course("t577", "COMP SCI 577", unsure=True)])
    assert audit(rules, [entry("c577")]).requirements[0].status == "needs_review"
    assert audit(rules, [entry("c577", None)]).requirements[0].status == "needs_review"
    assert audit(rules, []).requirements[0].status == "not_yet"


def test_planned_entry_fills_its_node_in_p():
    rules = program([course("t577", "COMP SCI 577")])
    a = audit(rules, [entry("c577", None, status="planned")])
    assert a.requirements[0].status == "in_progress"
    assert a.requirements[0].assigned[0].state == "planned"


# --- Grades on entries ----------------------------------------------------------------------


def test_completed_entry_needs_a_grade():
    with pytest.raises(ValidationError):
        entry("c577", None, status="completed")


def test_planned_entry_cannot_have_a_grade():
    with pytest.raises(ValidationError):
        entry("c577", "B", status="planned")


def test_t_grade_cannot_be_at_uw():
    with pytest.raises(ValidationError):
        entry("c577", "T", at_uw=True)


@pytest.mark.parametrize("grade", ["T", "S", "CR", "P"])
def test_non_letter_pass_counts_like_s(grade):
    rules = program([course("t577", "COMP SCI 577")])
    assert audit(rules, [entry("c577", grade, at_uw=False)]).status == "satisfied"


@pytest.mark.parametrize("grade", ["U", "N", "W"])
def test_failing_non_letter_grades_do_not_count(grade):
    rules = program([course("t577", "COMP SCI 577")])
    assert audit(rules, [entry("c577", grade)]).status == "not_yet"


# --- min_grade and letter_grades_only -------------------------------------------------------


@pytest.mark.parametrize(("parent", "child"), [("C", "B"), ("B", "C")])
def test_min_grade_stricter_of_parent_and_child_applies(parent, child):
    rules = program([all_of("top", min_grade=parent),
                     course("t577", "COMP SCI 577", "top", min_grade=child)])
    assert audit(rules, [entry("c577", "BC")]).status == "not_yet"
    assert audit(rules, [entry("c577", "B")]).status == "satisfied"


def test_min_grade_excludes_d_and_s():
    rules = program([course("t577", "COMP SCI 577", min_grade="C")])
    assert audit(rules, [entry("c577", "D")]).status == "not_yet"
    assert audit(rules, [entry("c577", "S")]).status == "not_yet"
    assert audit(rules, [entry("c577", "C")]).status == "satisfied"


def test_letter_grades_only_excludes_s():
    rules = program([course("t577", "COMP SCI 577")], letter_grades_only=True)
    assert audit(rules, [entry("c577", "S")]).status == "not_yet"
    assert audit(rules, [entry("c577", "D")]).status == "satisfied"


# --- Matching by code -----------------------------------------------------------------------


def test_cross_listing_matches_any_code():
    rules = program([course("m240", "MATH 240")])
    a = audit(rules, [entry("c240")])
    assert a.status == "satisfied"
    assert a.requirements[0].assigned[0].code == "MATH 240"


def test_renumbered_inactive_course_matches_by_code():
    rules = program([course("t577", "COMP SCI 577")])
    a = audit(rules, [entry("old577")])
    assert a.status == "satisfied"
    assert a.requirements[0].assigned[0].course_id == "old577"


# --- Repeats --------------------------------------------------------------------------------


def test_non_repeatable_course_counts_once_with_best_grade():
    rules = program([n_of("two", 2), course("a", "COMP SCI 577", "two"),
                     course("b", "COMP SCI 577", "two", order=2)])
    a = audit(rules, [entry("c577", "C", "1264"), entry("c577", "A", "1272")])
    assert a.status == "not_yet"
    assigned = [x for n in a.requirements for x in n.assigned]
    assert [(x.term, x.course_id) for x in assigned] == [("1272", "c577")]


def test_repeatable_course_counts_each_completion():
    rules = program([n_of("two", 2), course("a", "MATH 390", "two"),
                     course("b", "MATH 390", "two", order=2)])
    rec = [entry("m390", "B", "1264"), entry("m390", "B", "1272")]
    assert audit(rules, rec).status == "satisfied"
    once = program([n_of("two", 2), course("a", "MATH 390", "two"),
                    course("b", "MATH 390", "two", order=2)], count_repeats_once=["MATH 390"])
    assert audit(once, rec).status == "not_yet"


def test_repeat_ranking_f_then_in_progress_retake():
    rules = program([course("t577", "COMP SCI 577")])
    a = audit(rules, [entry("c577", "F", "1272"), entry("c577", None, "1274")])
    assert a.status == "in_progress"
    assert a.requirements[0].assigned[0].term == "1274"


def test_repeat_ranking_equal_grades_take_the_later_term():
    rules = program([course("t577", "COMP SCI 577")])
    a = audit(rules, [entry("c577", "B", "1274"), entry("c577", "B", "1262")])
    assert a.requirements[0].assigned[0].term == "1274"


def test_attempts_of_old_and_new_course_ids_are_one_course():
    rules = program([n_of("two", 2), course("a", "COMP SCI 577", "two"),
                     course("b", "COMP SCI 577", "two", order=2)])
    a = audit(rules, [entry("old577", "B", "1254"), entry("c577", "A", "1272")])
    assert by_id(a)["two"].status == "not_yet"


# --- Assignment -----------------------------------------------------------------------------


def _theory_and_electives():
    return program([
        n_of("theory", 1, order=1),
        course("t577", "COMP SCI 577", "theory", order=1),
        course("t520", "COMP SCI 520", "theory", order=2),
        n_of("electives", 2, order=2),
        course("e577", "COMP SCI 577", "electives", order=1),
        course("e520", "COMP SCI 520", "electives", order=2),
        course("e564", "COMP SCI 564", "electives", order=3),
    ])


def test_no_double_counting_uses_the_best_assignment():
    a = audit(_theory_and_electives(), [entry("c577"), entry("c520"), entry("c564")])
    nodes = by_id(a)
    assert nodes["theory"].status == "satisfied"
    assert nodes["electives"].status == "satisfied"
    used = [x.course_id for n in a.requirements for x in n.assigned]
    assert sorted(used) == ["c520", "c564", "c577"]


def test_a_course_fills_only_one_node():
    a = audit(_theory_and_electives(), [entry("c577")])
    used = [(n.id, x.course_id) for n in a.requirements for x in n.assigned]
    assert used == [("t577", "c577")]
    assert a.x_of_y.x == 1


def test_filling_more_nodes_beats_filling_fewer():
    # Goal 3: both children met beats one, even though n = 1 needs only one.
    rules = program([n_of("pick", 1), course("a", "COMP SCI 577", "pick"),
                     course("b", "COMP SCI 520", "pick", order=2)])
    a = audit(rules, [entry("c520"), entry("c577")])
    assert [(n.id, [x.course_id for x in n.assigned]) for n in a.requirements] == [
        ("pick", []), ("a", ["c577"]), ("b", ["c520"]),
    ]


def test_tie_break_gives_the_earlier_node_the_course():
    rules = program([n_of("pick", 1), course("a", "COMP SCI 240", "pick", order=2),
                     course("b", "MATH 240", "pick", order=1)])
    a = audit(rules, [entry("c240")])
    assert [(n.id, [x.code for x in n.assigned]) for n in a.requirements] == [
        ("pick", []), ("b", ["MATH 240"]), ("a", []),
    ]


# --- to_declare -----------------------------------------------------------------------------


def test_to_declare_has_its_own_assignment_and_status():
    rules = program([course("t577", "COMP SCI 577"), course("t520", "COMP SCI 520", order=2)],
                    to_declare=[course("d577", "COMP SCI 577")])
    a = audit(rules, [entry("c577")])
    assert a.requirements[0].status == "satisfied"
    assert a.to_declare[0].status == "satisfied"
    assert a.to_declare_status == "satisfied"
    assert a.x_of_y.model_dump() == {"x": 1, "y": 2}
    assert a.eligible


def test_to_declare_does_not_change_x_of_y_or_status():
    base = program([course("t577", "COMP SCI 577")])
    with_dec = program([course("t577", "COMP SCI 577")],
                       to_declare=[course("d520", "COMP SCI 520")])
    rec = [entry("c577")]
    a, b = audit(base, rec), audit(with_dec, rec)
    assert b.to_declare_status == "not_yet"
    assert (a.status, a.x_of_y, a.courses_remaining) == (b.status, b.x_of_y, b.courses_remaining)
    assert a.to_declare == [] and a.to_declare_status is None


# --- Notes, remaining, flags, output text ---------------------------------------------------


def test_notes_are_needs_review_but_do_not_cap_the_program():
    rules = program([course("t577", "COMP SCI 577")],
                    notes=[{"id": "conc", "text": "Must be completed with the degree.",
                            "source_quote": "illustrative"}])
    a = audit(rules, [entry("c577")])
    assert a.notes[0].status == "needs_review"
    assert a.status == "satisfied"  # notes are shown and flagged, never counted
    assert "needs_review" in a.flags
    assert audit(rules, []).status == "not_yet"


def test_courses_remaining_prefers_non_manual_children():
    rules = program([n_of("pick", 1), course("t577", "COMP SCI 577", "pick"),
                     manual("other", "pick", order=2)])
    a = audit(rules, [])
    assert a.courses_remaining == 1
    assert by_id(a)["pick"].status == "needs_review"


def test_courses_remaining_counts_manual_only_when_needed():
    rules = program([all_of("both"), course("t577", "COMP SCI 577", "both"),
                     manual("other", "both", order=2), course("t520", "COMP SCI 520", order=2)])
    a = audit(rules, [entry("c577")])
    assert a.courses_remaining == 1  # 0 for the manual, 1 for COMP SCI 520
    assert a.flags == ["degree_requirements_not_checked", "needs_review"]


def test_unsure_node_with_course_done_needs_no_more_courses():
    rules = program([course("t577", "COMP SCI 577", unsure=True)])
    a = audit(rules, [entry("c577")])
    assert (a.requirements[0].status, a.courses_remaining) == ("needs_review", 0)


def test_flags_for_major_and_certificate():
    rec = [entry("c577")]
    major = audit(program([course("t577", "COMP SCI 577")]), rec)
    cert = audit(program([course("t577", "COMP SCI 577")], type="certificate"), rec)
    assert major.flags == ["degree_requirements_not_checked"]
    assert cert.flags == ["sharing_disclaimer"]


def test_missing_text():
    rules = program([course("t577", "COMP SCI 577"),
                     all_of("both", order=2), course("t520", "COMP SCI 520", "both"),
                     manual("hand", "both", order=2, text="Consent of the department.")])
    nodes = by_id(audit(rules, [entry("c577")]))
    assert nodes["t577"].missing == []
    assert nodes["t520"].missing == ["COMP SCI 520"]
    assert nodes["both"].missing == []
    assert nodes["hand"].missing == ["Consent of the department."]


# --- Eligibility and discovery --------------------------------------------------------------


def _cert(slug, reqs, **kw):
    return program(reqs, slug=slug, type="certificate", **kw)


def test_eligibility_hides_excluded_programs():
    stat = _cert("stat-cert", [course("t577", "COMP SCI 577")], name="Statistics certificate",
                 declared_name="Statistics certificate", not_with=["Statistics major"])
    a = audit(stat, [], declared=["Statistics major"])
    assert (a.eligible, a.ineligible_because) == (False, ["Statistics major"])
    d = discover([stat], [entry("c577")], CAT, ["Statistics major"])
    assert d.cards == []
    assert [h.model_dump() for h in d.hidden] == [
        {"name": "Statistics certificate", "because": ["Statistics major"]}
    ]


def test_discovery_cards_threshold_order_and_declared():
    three = [course("a", "COMP SCI 577"), course("b", "COMP SCI 520", order=2),
             course("c", "COMP SCI 564", order=3)]
    full = _cert("full", three)  # 3/3 with one in progress
    two_of_three = _cert("two", [*three[:2], course("c", "MATH 390", order=3)])  # 2/3 ≥ 0.60
    one_of_two = _cert("half", [three[0], course("b", "MATH 390", order=2)])  # 1/2 < 0.60
    declared = _cert("mine", three, declared_name="Data Science certificate")
    rec = [entry("c577"), entry("c520"), entry("c564", None)]
    d = discover([one_of_two, two_of_three, declared, full], rec, CAT,
                 ["Data Science certificate"])
    assert [(c.slug, c.x_of_y.x, c.x_of_y.y, c.courses_remaining) for c in d.cards] == [
        ("full", 3, 3, 0), ("two", 2, 3, 1),
    ]
    assert d.hidden == []



def test_related_view_has_no_threshold_but_keeps_eligibility():
    three = [course("a", "COMP SCI 577"), course("b", "COMP SCI 520", order=2)]
    none_done = _cert("none", [course("x", "MATH 390")])  # 0/1
    half = _cert("half", three)  # 1/2
    barred = _cert("barred", three, not_with=["Statistics major"])
    declared = _cert("mine", three, declared_name="Data Science certificate")
    d = discover([none_done, half, barred, declared], [entry("c577")], CAT,
                 ["Data Science certificate", "Statistics major"], related=True)
    assert [(c.slug, c.x_of_y.x, c.x_of_y.y) for c in d.cards] == [("half", 1, 2), ("none", 0, 1)]
    assert [h.because for h in d.hidden] == [["Statistics major"]]


# --- Never guesses satisfied (property test) ------------------------------------------------


_CODES = ["COMP SCI 520", "COMP SCI 564", "COMP SCI 577", "MATH 390"]
_IDS = {"COMP SCI 520": "c520", "COMP SCI 564": "c564", "COMP SCI 577": "c577",
        "MATH 390": "m390"}


def _random_tree(rng: random.Random) -> list[dict]:
    nodes: list[dict] = []
    counter = iter(range(1000))

    def grow(parent: str | None, order: int, depth: int) -> None:
        nid = f"n{next(counter)}"
        unsure = rng.random() < 0.15
        kind = rng.choice(["course", "course", "manual", "all_of", "n_of"] if depth < 3
                          else ["course", "manual"])
        if kind in ("course", "manual"):
            extra = {"code": rng.choice(_CODES)} if kind == "course" else {"text": "by hand"}
            nodes.append(node(nid, kind, parent, order, unsure=unsure, **extra))
            return
        k = rng.randint(1, 3)
        extra = {"n": rng.randint(1, k)} if kind == "n_of" else {}
        nodes.append(node(nid, kind, parent, order, unsure=unsure, **extra))
        for i in range(k):
            grow(nid, i + 1, depth + 1)

    for i in range(rng.randint(1, 3)):
        grow(None, i + 1, 0)
    return nodes


def test_unknowns_never_make_anything_satisfied():
    rng = random.Random(639)
    for _ in range(300):
        rules = program(_random_tree(rng))
        rec = [entry(_IDS[c], rng.choice(["A", "C", "F", "I", "NR", None]),
                     term=rng.choice(["1262", "1264", "1272"]))
               for c in rng.sample(_CODES, rng.randint(0, 4))]
        known = [e if e.grade not in ("I", "NR") else e.model_copy(update={"grade": "F"})
                 for e in rec]
        a, b = audit(rules, rec), audit(rules, known)
        sat = {n.id for n in a.requirements if n.status == "satisfied"}
        assert sat == {n.id for n in b.requirements if n.status == "satisfied"}
        nodes = {n["id"]: n for n in rules.document.model_dump()["requirements"]}
        for n in a.requirements:
            if nodes[n.id]["unsure"] or nodes[n.id]["type"] == "manual":
                assert n.status in ("needs_review", "not_yet"), n
        assert (a.status == "satisfied") == (b.status == "satisfied")


# --- Performance guard ----------------------------------------------------------------------


def test_overlapping_lists_audit_quickly():
    """Illustrative shape like the CS BS: five lists of 8, Electives (n = 2) over all 40.

    The spec's Performance row uses the real cs-bs.json; this guards the search until then.
    """
    import time

    codes = [f"COMP SCI {400 + i}" for i in range(40)]
    cat = catalog(*[facts(f"c{i}", c) for i, c in enumerate(codes)])
    reqs = []
    for g in range(5):
        reqs.append(n_of(f"adv{g}", 1 + g % 2, order=g + 1))
        reqs += [course(f"a{g}_{i}", codes[g * 8 + i], f"adv{g}", order=i + 1) for i in range(8)]
    reqs.append(n_of("el", 2, order=6))
    reqs += [course(f"el_{i}", c, "el", order=i + 1) for i, c in enumerate(codes)]
    rec = [entry(f"c{i}") for i in random.Random(1).sample(range(40), 20)]
    start = time.perf_counter()
    a = audit(program(reqs), rec, cat=cat)
    assert time.perf_counter() - start < 0.4
    assert a.status == "satisfied"


# --- Determinism, purity, unsupported features ----------------------------------------------


def test_same_input_gives_byte_identical_json():
    rules = _theory_and_electives()
    rec = [entry("c577"), entry("c520", None), entry("c564", "I")]
    first = audit(rules, rec).model_dump_json()
    assert audit(rules, rec).model_dump_json() == first
    assert audit(rules, list(reversed(rec))).model_dump_json() == first


def test_engine_imports_no_web_database_or_model_code():
    code = (
        "import sys, audit_engine\n"
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "{'app', 'fastapi', 'starlette', 'sqlalchemy', 'pymysql', 'google', 'vertexai', "
        "'httpx', 'requests'}]\n"
        "assert not bad, bad\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize(
    "extra",
    [
        {"requirements": [node("p", "pool", set="x")],
         "course_sets": [{"id": "x", "label": "x", "source_quote": "q", "courses": ["MATH 390"]}]},
        {"constraints": [{"id": "t", "type": "totals", "label": "t", "min_courses": 7,
                          "source_quote": "q", "unsure": False, "unsure_reason": None}]},
        {"requirements": [course("a", "MATH 390", share_with=[{"node": "b", "courses": []}]),
                          course("b", "MATH 390", order=2)]},
        {"requirements": [node("s", "from_set", set="m", min_courses=1)],
         "course_sets": [{"id": "m", "label": "m", "source_quote": "q", "union": ["assigned"]}]},
    ],
)
def test_unsupported_features_raise(extra):
    reqs = extra.pop("requirements", [course("t577", "COMP SCI 577")])
    with pytest.raises(UnsupportedFeature):
        audit(program(reqs, **extra), [])
