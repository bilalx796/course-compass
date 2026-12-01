"""The OpenAPI document is a contract the frontend generates types from (docs/spec.md, API →
Conventions: response models). Every route documents a typed success response, and real
responses validate against it. Synthetic and illustrative data only."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import TypeAdapter

from app.main import create_app
from tests.auth.test_access import api_routes
from tests.smoke_inputs import SMOKE

from .conftest import WEB, People, add, needs_mysql, plan_body, settings


def test_every_route_documents_a_typed_success_response() -> None:
    spec = create_app(settings(), startup=None).openapi()
    loose = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            code, r = next((k, v) for k, v in op["responses"].items() if k.startswith("2"))
            schema = (r.get("content") or {}).get("application/json", {}).get("schema")
            if code != "204" and (not schema or set(schema) <= {"title"} or
                                  (schema.get("items") or {}).get("additionalProperties")):
                loose.append(f"{method.upper()} {path}")
    assert loose == []


def _documented() -> dict[tuple[str, str], tuple[int, Any]]:
    """(method, path) → (status, model) for routes that document their JSON by hand."""
    out = {}
    for route in api_routes():
        for status, info in (route.responses or {}).items():
            if int(status) < 300 and "model" in info:
                for method in route.methods:
                    out[(method, route.path)] = (int(status), info["model"])
    return out


def _check(model: Any, body: Any, where: tuple[str, str]) -> None:
    try:
        TypeAdapter(model).validate_python(body)
    except Exception as exc:  # pragma: no cover - the message is the point
        pytest.fail(f"{where}: the response does not match its documented model: {exc}")


@needs_mysql
def test_real_responses_match_their_documented_models(people: People) -> None:
    add(people.a, "900400", "1264")
    assert people.a.post("/api/plans", headers=WEB, json=plan_body()).status_code == 201
    callers = {"student": people.a, "admin": people.admin}
    documented = _documented()
    checked = set()
    for (method, path), inp in sorted(SMOKE.items(), key=lambda kv: kv[0][1]):
        if (method, path) not in documented or inp["role"] is None:
            continue
        r = callers[inp["role"]].request(method, path.format(**inp.get("path", {})),
                                         headers=WEB, json=inp.get("json"),
                                         params=inp.get("params"))
        status, model = documented[(method, path)]
        if r.status_code == status:
            _check(model, r.json(), (method, path))
            checked.add((method, path))

    # Admin routes whose smoke inputs are unknown ids: check them on the published version.
    versions = people.admin.get("/api/admin/rule-versions").json()
    vid = next(v["id"] for v in versions if v["status"] == "published" and v["kind"] == "program")
    for method, path, url in (
            ("GET", "/api/admin/rule-versions/{version_id}", f"/api/admin/rule-versions/{vid}"),
            ("GET", "/api/admin/rule-versions/{version_id}/export",
             f"/api/admin/rule-versions/{vid}/export")):
        r = people.admin.get(url)
        assert r.status_code == 200, url
        _check(documented[(method, path)][1], r.json(), (method, path))
        checked.add((method, path))

    # The routes a student and an admin can reach with real data are all covered.
    must = {("GET", "/api/audit/{slug}"), ("GET", "/api/discovery"), ("GET", "/api/prereqs"),
            ("POST", "/api/plans/project"), ("POST", "/api/plans/would-count"),
            ("GET", "/api/courses/search"), ("GET", "/api/courses/{course_id}"),
            ("POST", "/api/advisor/ask"), ("GET", "/api/admin/programs"),
            ("GET", "/api/admin/rule-versions"), ("GET", "/api/admin/rule-versions/{version_id}"),
            ("GET", "/api/admin/rule-versions/{version_id}/export")}
    assert must <= checked, must - checked
