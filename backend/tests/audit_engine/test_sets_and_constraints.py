"""Engine tests for course sets, from_set and credits nodes, caps and constraints.

docs/spec.md, Program rules → Engine tests. All documents are illustrative (see helpers.py).
"""

from __future__ import annotations

import random

from audit_engine import audit_program
from audit_engine.models import ProgramAudit

from .helpers import (
    all_of,
    catalog,
    course,
    course_set,
    credits,
    credits_rule,
    entry,
    facts,
    from_set,
    gpa,
    n_of,
    node,
    program,
)

CAT = catalog(
    facts("c240", "COMP SCI 240", "MATH 240"),
    facts("c300", "COMP SCI 300"),
    facts("c399", "COMP SCI 399"),
    facts("c400", "COMP SCI 400"),
    facts("c500", "COMP SCI 500"),
    facts("c577", "COMP SCI 577"),
    facts("c639", "COMP SCI 639", credits_min=1, credits_max=3),
    facts("m096", "MATH 096"),
    facts("m340", "MATH 340"),
    facts("m341", "MATH 341"),
    facts("m471", "MATH 471", "CURRIC 471"),
    facts("m531", "MATH 531"),
    facts("s309", "STAT 309"),
    facts("s311", "STAT 311"),
    facts("s340", "STAT 340"),
    facts("d1", "ECON 400"),
    facts("d2", "ECON 410"),
    facts("d3", "ECON 420"),
)

UPPER = course_set("upper", "COMP SCI 400–699",
                   filter={"subjects": ["COMP SCI"], "number_min": 400, "number_max": 699})
ALL_CS = course_set("all_cs", "All COMP SCI courses", filter={"subjects": ["COMP SCI"]})


def audit(rules, record, cat=CAT) -> ProgramAudit:
    return audit_program(rules, list(record), cat, [])


def nodes(a: ProgramAudit) -> dict:
    return {n.id: n for n in a.requirements}


def used(a: ProgramAudit, node_id: str) -> list[str]:
    return [x.course_id for x in nodes(a)[node_id].assigned]


# --- Course sets ----------------------------------------------------------------------------


def test_filter_range_exclude_and_any_code():
    math = course_set("m", "MATH 300–699 except 471",
                      filter={"subjects": ["MATH"], "number_min": 300, "number_max": 699,
                              "exclude": ["CURRIC 471"]})
    rules = program([from_set("pick", "m", min_courses=1)], course_sets=[math])
    assert audit(rules, [entry("c240")]).status == "not_yet"  # MATH 240 is below 300
    assert audit(rules, [entry("m471")]).status == "not_yet"  # excluded by its other code
    assert audit(rules, [entry("m096")]).status == "not_yet"  # "096" compares as 96
    assert audit(rules, [entry("m340")]).status == "satisfied"
    low = course_set("low", "MATH below 100", filter={"subjects": ["MATH"], "number_max": 99})
    assert audit(program([from_set("p", "low", min_courses=1)], course_sets=[low]),
                 [entry("m096")]).status == "satisfied"


def test_cross_listed_course_matches_a_filter_through_any_code():
    math = course_set("m", "MATH", filter={"subjects": ["MATH"]})
    rules = program([from_set("pick", "m", min_courses=1)], course_sets=[math])
    assert audit(rules, [entry("c240")]).status == "satisfied"


# --- Set nodes take only what they need -----------------------------------------------------


def test_from_set_takes_only_what_it_needs():
    rules = program([from_set("one", "upper", min_credits=3),
                     from_set("two", "upper", min_credits=6, order=2)], course_sets=[UPPER])
    a = audit(rules, [entry("c400"), entry("c500"), entry("c577")])
    assert used(a, "one") == ["c400"]
    assert used(a, "two") == ["c500", "c577"]
    assert a.status == "satisfied"
    alone = audit(program([from_set("one", "upper", min_credits=3)], course_sets=[UPPER]),
                  [entry("c400"), entry("c500"), entry("c577")])
    assert used(alone, "one") == ["c400"]  # the other two stay free


def test_no_assigned_course_is_removable():
    rules = program([from_set("four", "upper", min_credits=4)], course_sets=[UPPER])
    a = audit(rules, [entry("c400", credits=3), entry("c500", credits=3),
                      entry("c639", credits=1)])
    assert used(a, "four") == ["c400", "c500"]  # 6 credits; dropping either leaves 3 < 4


def test_unmet_set_node_takes_every_eligible_course():
    rules = program([from_set("lots", "upper", min_credits=12)], course_sets=[UPPER])
    a = audit(rules, [entry("c400"), entry("c500")])
    assert used(a, "lots") == ["c400", "c500"]
    assert nodes(a)["lots"].missing == ["6 more credits from COMP SCI 400–699"]
    assert a.courses_remaining == 2


# --- credits nodes --------------------------------------------------------------------------

CORE = course_set("core", "Core", courses=["STAT 309", "STAT 311", "STAT 340"])
DOMAIN = course_set("domain", "Domain", courses=["ECON 400", "ECON 410", "ECON 420"])


def _electives(**limits):
    return program(
        [credits("el", 15, child_limits=[{"child": "dom", **limits}]),
         from_set("cor", "core", "el", order=1), from_set("dom", "domain", "el", order=2)],
        course_sets=[CORE, DOMAIN],
    )


def test_credits_child_max_credits_caps_a_child():
    rec = [entry("s309"), entry("s311"), entry("d1"), entry("d2"), entry("d3")]
    a = audit(_electives(max_credits=6), rec)
    assert used(a, "dom") == ["d1", "d2"]  # the third is wholly over the cap and stays free
    assert nodes(a)["el"].status == "not_yet"
    assert nodes(a)["el"].missing == ["3 more credits from el"]


def test_credits_crossing_the_cap_counts_partly_in_credits_fully_in_courses():
    rules = program(
        [credits("el", 7, min_courses=3, child_limits=[{"child": "dom", "max_credits": 4}]),
         from_set("cor", "core", "el", order=1), from_set("dom", "domain", "el", order=2)],
        course_sets=[CORE, DOMAIN],
    )
    a = audit(rules, [entry("s309"), entry("d1"), entry("d2"), entry("d3")])
    assert used(a, "dom") == ["d1", "d2"]  # 3 + 1 counted credits; d3 is wholly over
    assert nodes(a)["el"].status == "satisfied"  # 3 + 4 = 7 credits, 3 courses


def test_credits_child_floor_and_remaining():
    rules = program(
        [credits("el", 6, child_limits=[{"child": "fun", "min_credits": 3}]),
         from_set("fun", "core", "el", order=1, label="Fundamental"),
         from_set("dom", "domain", "el", order=2)],
        course_sets=[course_set("core", "Fundamental", courses=["STAT 309"]), DOMAIN],
    )
    a = audit(rules, [entry("d1"), entry("d2")])
    assert nodes(a)["el"].status == "not_yet"
    assert nodes(a)["el"].missing == ["3 more credits from Fundamental"]
    assert a.courses_remaining == 1
    done = audit(rules, [entry("d1"), entry("s309")])
    assert nodes(done)["el"].status == "satisfied"


def test_caps_limit_courses_from_a_set():
    probability = course_set("prob", "Introductory Probability",
                             courses=["STAT 309", "STAT 311"])
    rules = program([from_set("stats", "core", min_courses=2,
                              caps=[{"set": "prob", "max_courses": 1}])],
                    course_sets=[CORE, probability])
    assert audit(rules, [entry("s309"), entry("s311")]).status == "not_yet"
    assert audit(rules, [entry("s309"), entry("s340")]).status == "satisfied"


def test_variable_credits_count_as_entered():
    rules = program([from_set("two", "upper", min_credits=2)],
                    course_sets=[UPPER], constraints=[gpa("g", "upper", 3.5)])
    a = audit(rules, [entry("c639", "A", credits=2), entry("c400", "C", credits=3)])
    assert a.constraints[0].detail == "GPA 2.800 on 5 credits"  # (4×2 + 2×3) / 5
    assert nodes(audit(rules, [entry("c639", "A", credits=2)]))["two"].status == "satisfied"
    short = audit(rules, [entry("c639", "A", credits=1)])
    assert nodes(short)["two"].missing == ["1 more credit from COMP SCI 400–699"]


# --- Output text ----------------------------------------------------------------------------


def test_plurals_and_course_sentences():
    one = program([from_set("p", "upper", min_credits=4)], course_sets=[UPPER])
    assert nodes(audit(one, [entry("c400")]))["p"].missing == [
        "1 more credit from COMP SCI 400–699"]
    half = program([from_set("p", "upper", min_credits=4.5)], course_sets=[UPPER])
    assert nodes(audit(half, [entry("c400")]))["p"].missing == [
        "1.5 more credits from COMP SCI 400–699"]
    courses = program([from_set("p", "upper", min_courses=2)], course_sets=[UPPER])
    assert nodes(audit(courses, [entry("c400")]))["p"].missing == [
        "1 more course from COMP SCI 400–699"]
    assert nodes(audit(courses, []))["p"].missing == ["2 more courses from COMP SCI 400–699"]


# --- Constraints ----------------------------------------------------------------------------


def test_constraint_in_the_goal_leaves_a_d_free():
    major = course_set("major", "COMP SCI and major courses", union=["all_cs", "assigned"])
    rules = program(
        [n_of("lin", 1), course("m340", "MATH 340", "lin"),
         course("m341", "MATH 341", "lin", order=2)],
        course_sets=[ALL_CS, major], constraints=[gpa("major_gpa", "major")],
    )
    rec = [entry("c300", "C"), entry("c400", "C"), entry("m341", "C"), entry("m340", "D")]
    a = audit(rules, rec)
    assert used(a, "m341") == ["m341"] and used(a, "m340") == []
    assert a.constraints[0].status == "satisfied"
    assert a.constraints[0].detail == "GPA 2.000 on 9 credits"


def test_assigned_set_counts_every_graded_attempt():
    major = course_set("major", "Major courses", union=["assigned"])
    rules = program([course("m341", "MATH 341")], course_sets=[major],
                    constraints=[gpa("g", "major")])
    a = audit(rules, [entry("m341", "F", "1262"), entry("m341", "B", "1272")])
    assert a.constraints[0].detail == "GPA 1.500 on 6 credits"  # the F still counts


def test_gpa_rounding_is_unrounded_and_displays_three_decimals():
    rules = program([course("c300", "COMP SCI 300")], course_sets=[ALL_CS],
                    constraints=[gpa("g", "all_cs")])
    a = audit(rules, [entry("c300", "C", credits=249), entry("c400", "D", credits=1)])
    assert a.constraints[0].detail == "GPA 1.996 on 250 credits"
    assert a.constraints[0].status == "not_yet"


def test_gpa_residence_min_credits_and_in_progress():
    rules = program([course("c300", "COMP SCI 300")], course_sets=[UPPER],
                    constraints=[gpa("g", "upper", residence_only=True, min_credits=15)])
    graded = [entry(c, "B", credits=4) for c in ("c400", "c500", "c577")]  # 12 credits
    a = audit(rules, [*graded, entry("c639", None, credits=3)])
    assert a.constraints[0].status == "in_progress"
    assert a.constraints[0].detail == "GPA 3.000 on 12 credits"
    away = audit(rules, [*graded, entry("c639", "A", credits=3, at_uw=False)])
    assert away.constraints[0].status == "not_yet"  # transferred credits are not in residence
    weighted = audit(rules, [entry("c400", "A", credits=12), entry("c500", "C", credits=3)])
    assert weighted.constraints[0].detail == "GPA 3.600 on 15 credits"
    assert weighted.constraints[0].status == "satisfied"


def test_gpa_with_no_graded_courses():
    rules = program([course("c300", "COMP SCI 300")], course_sets=[UPPER],
                    constraints=[gpa("g", "upper")])
    a = audit(rules, [entry("c400", "T", at_uw=False), entry("c500", None)])
    assert a.constraints[0].status == "not_yet"
    assert a.constraints[0].detail == "no graded courses yet"
    assert a.status == "not_yet"


def test_credits_constraint_residence_and_unknowns():
    rules = program([course("c300", "COMP SCI 300")], course_sets=[ALL_CS],
                    constraints=[credits_rule("campus", "all_cs", 6, residence_only=True)])
    rec = [entry("c300"), entry("c400", "A", at_uw=False)]
    a = audit(rules, rec)
    assert (a.constraints[0].status, a.constraints[0].detail) == ("not_yet", "3 of 6 credits")
    with_i = audit(rules, [*rec, entry("c500", "I")])
    assert with_i.constraints[0].status == "needs_review"
    assert with_i.status == "needs_review" and "needs_review" in with_i.flags


def test_unsure_constraint_is_capped():
    rule = gpa("g", "all_cs", unsure=True, unsure_reason="illustrative")
    rules = program([course("c300", "COMP SCI 300")], course_sets=[ALL_CS], constraints=[rule])
    assert audit(rules, [entry("c300", "A")]).constraints[0].status == "needs_review"


# --- Never guesses satisfied, with sets and constraints -------------------------------------


def test_unknowns_never_make_anything_satisfied_with_sets():
    codes = ["COMP SCI 400", "COMP SCI 500", "COMP SCI 577", "STAT 309", "STAT 311", "ECON 400"]
    ids = dict(zip(codes, ["c400", "c500", "c577", "s309", "s311", "d1"], strict=True))
    rng = random.Random(2026)
    for _ in range(150):
        reqs, k = [], 0
        for top in range(rng.randint(1, 3)):
            kind = rng.choice(["course", "from_set", "credits", "all_of"])
            nid = f"n{k}"
            k += 1
            unsure = rng.random() < 0.15
            if kind == "course":
                reqs.append(course(nid, rng.choice(codes), order=top + 1, unsure=unsure))
            elif kind == "from_set":
                reqs.append(from_set(nid, rng.choice(["upper", "core"]), order=top + 1,
                                     min_credits=rng.choice([3, 6]), unsure=unsure))
            elif kind == "credits":
                reqs.append(credits(nid, rng.choice([3, 6, 9]), order=top + 1, unsure=unsure))
                reqs.append(from_set(f"{nid}a", "upper", nid, 1))
                reqs.append(from_set(f"{nid}b", "core", nid, 2))
            else:
                reqs.append(all_of(nid, order=top + 1, unsure=unsure))
                reqs.append(course(f"{nid}a", rng.choice(codes), nid, 1))
                reqs.append(node(f"{nid}m", "manual", nid, 2, text="by hand"))
        rules = program(reqs, course_sets=[UPPER, CORE, ALL_CS],
                        constraints=[gpa("g", "all_cs")])
        rec = [entry(ids[c], rng.choice(["A", "C", "D", "I", "NR", None]))
               for c in rng.sample(codes, rng.randint(0, 5))]
        known = [e if e.grade not in ("I", "NR") else e.model_copy(update={"grade": "W"})
                 for e in rec]
        a, b = audit(rules, rec), audit(rules, known)

        def sat(x: ProgramAudit) -> set[str]:
            return {n.id for n in x.requirements if n.status == "satisfied"} | {
                c.id for c in x.constraints if c.status == "satisfied"}

        assert sat(a) == sat(b)
        assert (a.status == "satisfied") == (b.status == "satisfied")


def test_lists_electives_and_gpa_rules_audit_quickly():
    """Illustrative shape like the CS BS: five lists of 8, an upper-level electives set, a GPA over
    COMP SCI and assigned courses, an upper-level GPA and a residence credits rule. The spec's
    Performance row uses the real cs-bs.json; this guards the search until then."""
    import time

    codes = [f"COMP SCI {400 + i}" for i in range(40)]
    cat = catalog(*[facts(f"u{i}", c) for i, c in enumerate(codes)], *CAT.values())
    reqs = [n_of("lin", 1, order=1), course("l340", "MATH 340", "lin", 1),
            course("l341", "MATH 341", "lin", 2)]
    for g in range(5):
        reqs.append(n_of(f"adv{g}", 1 + g % 2, order=g + 2))
        reqs += [course(f"a{g}_{i}", codes[g * 8 + i], f"adv{g}", i + 1) for i in range(8)]
    reqs.append(from_set("el", "upper", order=7, min_courses=2))
    major = course_set("major", "COMP SCI and major courses", union=["all_cs", "assigned"])
    rules = program(reqs, course_sets=[UPPER, ALL_CS, major], constraints=[
        gpa("g", "major"), gpa("u", "upper", residence_only=True, min_credits=15),
        credits_rule("c", "all_cs", 15, residence_only=True)])
    rng = random.Random(1)
    rec = [entry("m340", "D"), entry("m341", "C"), entry("c300", "C")] + [
        entry(f"u{i}", rng.choice(["A", "B", "C", "D", None])) for i in rng.sample(range(40), 16)]
    start = time.perf_counter()
    a = audit(rules, rec, cat=cat)
    assert time.perf_counter() - start < 0.4
    assert a.x_of_y.y == 7
    # The GPA stays above 2.0 even with the D, so filling both Linear Algebra nodes is best.
    assert used(a, "l341") == ["m341"] and used(a, "l340") == ["m340"]
    assert a.constraints[0].status == "satisfied"


def test_same_input_gives_byte_identical_json_with_sets():
    rules = _electives(max_credits=6)
    rec = [entry("s309"), entry("d3"), entry("d1", None), entry("d2", "I")]
    first = audit(rules, rec).model_dump_json()
    assert audit(rules, list(reversed(rec))).model_dump_json() == first
