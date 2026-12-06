"""A sample input for every route (docs/spec.md, Course data import → Import tests, "Smoke inputs
are complete" and "App never calls UW"). Adding a route without an entry here fails CI.

`role` is who calls it (None = anonymous). Path parameters are filled from `path`. Inputs are
illustrative and match the fixtures in tests/api/conftest.py.
"""

from __future__ import annotations

from typing import Any

PLAN = {"name": "Smoke plan", "programs": ["illustrative"],
        "entries": [{"course_id": "900577", "term": "1274", "credits": 3}]}
ENTRY = {"course_id": "900400", "term": "1264", "status": "completed", "grade": "B",
         "credits": 3, "at_uw": True}

SMOKE: dict[tuple[str, str], dict[str, Any]] = {
    ("GET", "/api/health"): {"role": None},
    ("GET", "/api/demo-accounts"): {"role": None},
    ("POST", "/api/auth/signup"): {"role": None,
                                   "json": {"username": "smoke_signup",
                                            "password": "synthetic-pass-123"}},
    ("POST", "/api/auth/signin"): {"role": None,
                                   "json": {"username": "nobody_here",
                                            "password": "synthetic-pass-123"}},
    ("POST", "/api/auth/signout"): {"role": "student"},
    ("GET", "/api/me"): {"role": "student"},
    ("PUT", "/api/me/declared-programs"): {"role": "student", "json": {"names": ["Other major"]}},
    ("GET", "/api/program-names"): {"role": "admin"},
    ("GET", "/api/record"): {"role": "student"},
    ("POST", "/api/record"): {"role": "student", "json": ENTRY},
    ("PATCH", "/api/record/{entry_id}"): {"role": "student", "path": {"entry_id": 999999},
                                          "json": {"grade": "A"}},
    ("DELETE", "/api/record/{entry_id}"): {"role": "student", "path": {"entry_id": 999999}},
    ("POST", "/api/record/parse"): {"role": "student", "json": {"text": "COMP SCI 400 3.00 B"}},
    ("POST", "/api/record/batch"): {"role": "student", "json": {"entries": [ENTRY]}},
    ("GET", "/api/courses/search"): {"role": "student",
                                    "params": {"q": "comp sci 520", "mode": "picker"}},
    ("GET", "/api/courses/{course_id}"): {"role": "student", "path": {"course_id": "900577"}},
    ("GET", "/api/programs"): {"role": "student"},
    ("GET", "/api/audit/{slug}"): {"role": "student", "path": {"slug": "illustrative"}},
    ("GET", "/api/discovery"): {"role": "student"},
    ("GET", "/api/prereqs"): {"role": "student",
                              "params": {"course_id": "900577", "term": "1274"}},
    ("GET", "/api/plans"): {"role": "student"},
    ("POST", "/api/plans"): {"role": "student", "json": PLAN},
    ("POST", "/api/plans/project"): {"role": "student",
                                     "json": {"programs": [], "entries": PLAN["entries"]}},
    ("POST", "/api/plans/would-count"): {"role": "student", "json": {
        "programs": [], "entries": [], "candidates": [{"course_id": "900520", "term": "1274"}]}},
    ("GET", "/api/plans/{plan_id}"): {"role": "student", "path": {"plan_id": 999999}},
    ("PUT", "/api/plans/{plan_id}"): {"role": "student", "path": {"plan_id": 999999},
                                      "json": PLAN},
    ("DELETE", "/api/plans/{plan_id}"): {"role": "student", "path": {"plan_id": 999999}},
    ("POST", "/api/advisor/ask"): {"role": "student",
                                  "json": {"question": "What should I take next?"}},
    # Admin: unknown ids and courses, so no draft is changed and no import job starts.
    ("GET", "/api/admin/programs"): {"role": "admin"},
    ("GET", "/api/admin/rule-versions"): {"role": "admin"},
    ("GET", "/api/admin/rule-versions/{version_id}"): {"role": "admin",
                                                       "path": {"version_id": 999999}},
    ("POST", "/api/admin/rule-versions"): {"role": "admin", "json": {
        "kind": "prereq", "course_id": "999999", "source_text": "Illustrative smoke text."}},
    ("PUT", "/api/admin/rule-versions/{version_id}"): {
        "role": "admin", "path": {"version_id": 999999},
        "json": {"document": {}, "source_text": "Illustrative smoke text."}},
    ("POST", "/api/admin/rule-versions/{version_id}/approve"): {
        "role": "admin", "path": {"version_id": 999999}, "json": {}},
    ("POST", "/api/admin/rule-versions/{version_id}/discard"): {
        "role": "admin", "path": {"version_id": 999999}},
    ("GET", "/api/admin/rule-versions/{version_id}/export"): {
        "role": "admin", "path": {"version_id": 999999}},
    ("POST", "/api/admin/imports"): {"role": "admin",
                                     "json": {"kind": "prereq", "course_id": "999999"}},
    ("POST", "/api/admin/imports/prereq-batch"): {"role": "admin",
                                                  "json": {"program_slug": "no-such-program"}},
    ("GET", "/api/admin/imports/{import_id}"): {"role": "admin", "path": {"import_id": 999999}},
    ("GET", "/api/admin/imports"): {"role": "admin", "params": {"batch_id": "no-such-batch"}},
}

# A sample call for every advisor tool ("Smoke inputs are complete", "Tools never write").
TOOL_SMOKE: dict[str, dict[str, Any]] = {
    "get_record": {},
    "run_audit": {"program_slug": "illustrative"},
    "run_discovery": {},
    "search_courses": {"query": "comp sci"},
    "get_course": {"code": "COMP SCI 577"},
    "check_prereqs": {"code": "COMP SCI 577", "term": "1274"},
    "simulate_plan": {"terms": [{"term": "1274", "codes": ["COMP SCI 577"]}],
                      "programs": ["illustrative"]},
}
