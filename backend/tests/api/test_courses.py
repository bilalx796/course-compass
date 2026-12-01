"""GET /api/courses/search and GET /api/courses/{course_id} (docs/spec.md, API → Courses). Courses
are the illustrative fixtures in conftest.py; today is 2026-11-29."""

from __future__ import annotations

from .conftest import People, needs_mysql

pytestmark = needs_mysql


def test_picker_search_includes_inactive_courses(people: People) -> None:
    r = people.a.get("/api/courses/search", params={"q": "cs 300", "mode": "picker"})
    assert r.status_code == 200
    [hit] = r.json()
    assert hit == {"course_id": "900300", "code": "COMP SCI 300", "title": "Illustrative course",
                   "credits": "3", "credits_min": 3.0, "credits_max": 3.0,
                   "typically_offered": None, "active": False, "last_taught": "Fall 2026"}


def test_catalog_search_leaves_out_inactive_courses(people: People) -> None:
    r = people.a.get("/api/courses/search", params={"q": "cs 300", "mode": "catalog"})
    assert r.status_code == 200 and r.json() == []


def test_search_returns_credit_ranges_and_is_open_to_admins(people: People) -> None:
    r = people.admin.get("/api/courses/search", params={"q": "COMP SCI 540", "mode": "picker"})
    assert r.status_code == 200
    assert [(h["code"], h["credits"], h["credits_min"], h["credits_max"]) for h in r.json()] == \
        [("COMP SCI 540", "1–3", 1.0, 3.0)]


def test_search_rejects_bad_input(people: People) -> None:
    for params, field in (({"q": "   ", "mode": "picker"}, "q"),
                          ({"q": "x" * 101, "mode": "picker"}, "q"),
                          ({"q": "comp", "mode": "picker", "subject": "HISTORY"}, "subject")):
        r = people.a.get("/api/courses/search", params=params)
        assert r.status_code == 422, params
        assert field in r.json()["error"]["fields"], params
    for params in ({"q": "comp", "mode": "everything"}, {"q": "comp"},
                   {"q": "comp", "mode": "picker", "limit": 21}):
        assert people.a.get("/api/courses/search", params=params).status_code == 422, params


def test_course_detail(people: People) -> None:
    r = people.a.get("/api/courses/900540")
    assert r.status_code == 200
    body = r.json()
    assert body["course_id"] == "900540"
    assert body["code"] == "COMP SCI 540"
    assert (body["credits"], body["credits_min"], body["credits_max"]) == ("1–3", 1.0, 3.0)
    assert body["requisites_note"] == "catalog text — not checked by the engine"


def test_course_detail_of_an_inactive_course_says_so(people: People) -> None:
    body = people.a.get("/api/courses/900300").json()
    assert body["active"] is False and body["note"] == "not in the current catalog"


def test_unknown_course_is_404(people: People) -> None:
    assert people.a.get("/api/courses/999999").status_code == 404
    assert people.a.get("/api/courses/" + "9" * 41).status_code == 404


def test_courses_need_a_sign_in(world: None) -> None:
    from .conftest import client
    with client() as anon:
        assert anon.get("/api/courses/search", params={"q": "cs", "mode": "picker"}) \
            .status_code == 401
        assert anon.get("/api/courses/900577").status_code == 401
