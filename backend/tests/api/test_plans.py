"""Plans, projection and would-count (docs/spec.md, API → Plans, Projection and
would-count-toward, API tests; Data model → Plans; Access tests "Cross-user"). Synthetic students,
illustrative courses and rules."""

from __future__ import annotations

from sqlalchemy import text

from app.db import get_engine
from app.users import utcnow

from .conftest import SLUG, WEB, add, needs_mysql, plan_body

pytestmark = needs_mysql


def post(c, body):
    return c.post("/api/plans", headers=WEB, json=body)


def counts() -> dict[str, int]:
    with get_engine().connect() as c:
        return {t: c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
                for t in ("plans", "plan_entries", "record_entries")}


def test_create_get_replace_delete(people):
    r = post(people.a, plan_body())
    assert r.status_code == 201
    plan = r.json()
    assert plan["entries"][0] | {"started": None} == {
        "course_id": "900577", "code": "COMP SCI 577", "title": "Illustrative course",
        "term": "1274", "credits": 3.0, "started": None}
    [summary] = people.a.get("/api/plans").json()
    assert (summary["term_count"], summary["course_count"]) == (1, 1)
    assert people.a.get(f"/api/plans/{plan['id']}").json()["name"] == "Illustrative plan"
    r = people.a.put(f"/api/plans/{plan['id']}", headers=WEB, json=plan_body(
        "Renamed", [{"course_id": "900520", "term": "1276", "credits": 3},
                    {"course_id": "900540", "term": "1276", "credits": 2}]))
    assert (r.status_code, r.json()["name"], len(r.json()["entries"])) == (200, "Renamed", 2)
    assert people.a.delete(f"/api/plans/{plan['id']}", headers=WEB).status_code == 204
    assert people.a.get("/api/plans").json() == []
    assert counts()["plan_entries"] == 0


def test_save_rules(people):
    add(people.a, "900400", "1264")
    cases = {
        "1272 has started": [{"course_id": "900577", "term": "1272", "credits": 3}],
        "inactive": [{"course_id": "900300", "term": "1274", "credits": 3}],
        "unknown": [{"course_id": "999999", "term": "1274", "credits": 3}],
        "on the record": [{"course_id": "900400", "term": "1274", "credits": 3}],
        "credits": [{"course_id": "900577", "term": "1274", "credits": 5}],
        "twice": [{"course_id": "900577", "term": "1274", "credits": 3}] * 2,
    }
    for why, entries in cases.items():
        assert post(people.a, plan_body(entries=entries)).status_code == 422, why
    assert post(people.a, {**plan_body(), "programs": ["nope"]}).status_code == 422
    repeat = [{"course_id": "900390", "term": "1274", "credits": 3}]
    add(people.a, "900390", "1262")
    assert post(people.a, plan_body(entries=repeat)).status_code == 201  # repeatable


def test_limits_on_terms_and_courses(people):
    terms = ["1274", "1276", "1282", "1284", "1286", "1292", "1294", "1296", "1302", "1304",
             "1306"]
    eleven_terms = [{"course_id": "900577", "term": t, "credits": 3} for t in terms]
    assert post(people.a, plan_body(entries=eleven_terms)).status_code == 422


def test_name_taken_and_five_plans(people):
    for i in range(5):
        assert post(people.a, plan_body(f"Plan {i}", entries=[])).status_code == 201
    assert post(people.a, plan_body("Plan 0", entries=[])).status_code == 409
    assert post(people.a, plan_body("Plan 5", entries=[])).status_code == 409
    assert post(people.b, plan_body("Plan 0", entries=[])).status_code == 201  # names are per user


def test_plan_from_another_students_run_is_refused(people):
    with get_engine().begin() as c:
        bid = c.execute(text("SELECT id FROM users WHERE username = 'synthetic_b'")).scalar_one()
        aid = c.execute(text("SELECT id FROM users WHERE username = 'synthetic_a'")).scalar_one()
        for uid, status in ((bid, "answered"), (aid, "incomplete"), (aid, "answered")):
            c.execute(text("INSERT INTO advisor_runs (user_id, question, status, model_id, "
                           "prompt_version, tool_calls, created_at) VALUES (:u, 'q', :s, 'mock', "
                           "'v1', JSON_ARRAY(), :t)"), {"u": uid, "s": status, "t": utcnow()})
        runs = c.execute(text("SELECT id, user_id, status FROM advisor_runs ORDER BY id")).all()
    others, incomplete, mine = (r[0] for r in runs)
    assert post(people.a, plan_body(from_advisor_run_id=others)).status_code == 422
    assert post(people.a, plan_body(from_advisor_run_id=incomplete)).status_code == 422
    assert post(people.a, plan_body(from_advisor_run_id=mine)).status_code == 201


def test_cross_user_plan_is_404_and_unchanged(people):
    pid = post(people.b, plan_body()).json()["id"]
    assert people.a.get(f"/api/plans/{pid}").status_code == 404
    assert people.a.put(f"/api/plans/{pid}", headers=WEB, json=plan_body("Mine")
                        ).status_code == 404
    assert people.a.delete(f"/api/plans/{pid}", headers=WEB).status_code == 404
    assert people.b.get(f"/api/plans/{pid}").json()["name"] == "Illustrative plan"


def test_projection_shows_unmet_prereq_and_writes_nothing(people):
    before = counts()
    r = people.a.post("/api/plans/project", headers=WEB, json={
        "programs": [SLUG], "entries": [{"course_id": "900577", "term": "1274", "credits": 3},
                                        {"course_id": "900520", "term": "1272", "credits": 3}]})
    assert r.status_code == 200
    body = r.json()
    assert [p["result"]["result"] for p in body["prereqs"]] == ["not_met", "none_listed"]
    assert body["credits_by_term"] == {"1272": 3.0, "1274": 3.0}
    assert body["started_terms"] == ["1272"]
    [audit] = body["audits"]
    assert audit["slug"] == SLUG
    theory = {n["id"]: n for n in audit["requirements"]}["theory"]
    assert theory["status"] == "in_progress"  # planned courses count in scenario P
    assert counts() == before


def test_projection_counts_planned_prereqs_in_earlier_terms(people):
    r = people.a.post("/api/plans/project", headers=WEB, json={
        "programs": [], "entries": [{"course_id": "900400", "term": "1274", "credits": 3},
                                    {"course_id": "900577", "term": "1276", "credits": 3}]})
    results = {p["course_id"]: p["result"]["result"] for p in r.json()["prereqs"]}
    assert results["900577"] == "met_if_planned"


def test_would_count(people):
    add(people.a, "900520", "1264")  # Theory is filled by COMP SCI 520
    r = people.a.post("/api/plans/would-count", headers=WEB, json={
        "programs": [SLUG], "entries": [],
        "candidates": [{"course_id": "900400", "term": "1274"},
                       {"course_id": "900577", "term": "1274"}]})
    assert r.status_code == 200
    by_id = {x["course_id"]: x for x in r.json()["results"]}
    assert [c["requirement_id"] for c in by_id["900400"]["counts_toward"]] == ["el_set"]
    assert by_id["900400"]["prereq"]["result"] == "none_listed"
    assert by_id["900400"]["problem"] is None
    # COMP SCI 577 would only go to the electives set too: Theory is already filled.
    assert "theory" not in [c["requirement_id"] for c in by_id["900577"]["counts_toward"]]


def would_count(c, entries, candidates):
    return c.post("/api/plans/would-count", headers=WEB, json={
        "programs": [SLUG], "entries": entries, "candidates": candidates})


def test_would_count_gives_each_candidate_its_own_problem(people):
    add(people.a, "900400", "1264")
    add(people.a, "900390", "1262")
    r = would_count(people.a, [{"course_id": "900577", "term": "1274", "credits": 3}], [
        {"course_id": "900400", "term": "1274"},   # non-repeatable, on the record
        {"course_id": "900390", "term": "1274"},   # repeatable, on the record
        {"course_id": "900577", "term": "1274"},   # already in that term
        {"course_id": "900300", "term": "1274"},   # inactive
        {"course_id": "900520", "term": "1274"}])
    assert r.status_code == 200
    results = r.json()["results"]
    assert [x["course_id"] for x in results] == ["900400", "900390", "900577", "900300", "900520"]
    assert [x["problem"] for x in results] == [
        "Already on your record.", None, "This course is already in that term.",
        "Not a course in the current catalog.", None]
    for x in results:
        if x["problem"]:
            assert (x["counts_toward"], x["prereq"]) == ([], None)
        else:
            assert x["prereq"]["result"]


def test_would_count_allows_a_course_not_passed_unless_it_is_being_retaken(people):
    add(people.a, "900400", "1262", grade="F")
    candidate = [{"course_id": "900400", "term": "1274"}]
    assert would_count(people.a, [], candidate).json()["results"][0]["problem"] is None
    add(people.a, "900400", "1272", status="in_progress", grade=None)
    assert would_count(people.a, [], candidate).json()["results"][0]["problem"] == \
        "Already on your record."


def test_would_count_limits_apply_per_candidate(people):
    terms = ["1274", "1276", "1282", "1284", "1286", "1292", "1294", "1296", "1302", "1304",
             "1306", "1312"]
    plan = [{"course_id": "900577", "term": t, "credits": 3} for t in terms[:9]]
    # Each candidate alone makes 10 terms; together they would make 11.
    r = would_count(people.a, plan, [{"course_id": "900520", "term": terms[9]},
                                     {"course_id": "900520", "term": terms[10]}])
    assert [x["problem"] for x in r.json()["results"]] == [None, None]
    plan.append({"course_id": "900577", "term": terms[9], "credits": 3})
    r = would_count(people.a, plan, [{"course_id": "900520", "term": terms[10]},
                                     {"course_id": "900520", "term": terms[0]}])
    assert [x["problem"] for x in r.json()["results"]] == [
        "A plan holds at most 10 terms.", None]


def test_would_count_refuses_an_invalid_plan(people):
    r = would_count(people.a, [{"course_id": "900300", "term": "1274", "credits": 3}],
                    [{"course_id": "900520", "term": "1274"}])
    assert r.status_code == 422
    assert "entries[0].course_id" in r.json()["error"]["fields"]
