"""Admin sees no student data (Access tests), and the smoke-input tests (Course data import →
Import tests: "Smoke inputs are complete", "App never calls UW"). Synthetic data only."""

from __future__ import annotations

import socket

from fastapi.routing import APIRoute

from app.main import create_app
from tests.auth.test_access import _roles, api_routes
from tests.smoke_inputs import SMOKE

from .conftest import WEB, add, client, needs_mysql, plan_body, settings

STUDENT_MARKERS = ("900400", "Admin must not see this plan")


def _routes() -> list[tuple[str, str, APIRoute]]:
    return [(m, r.path, r) for r in api_routes() for m in sorted(r.methods)]


def test_smoke_inputs_are_complete():
    missing = [(m, p) for m, p, _ in _routes() if (m, p) not in SMOKE]
    assert missing == []
    stale = set(SMOKE) - {(m, p) for m, p, _ in _routes()}
    assert stale == set()


@needs_mysql
def test_admin_sees_no_student_data(people):
    add(people.a, "900400", "1264")
    people.a.post("/api/plans", headers=WEB,
                  json=plan_body("Admin must not see this plan"))
    for method, path, route in _routes():
        if "admin" not in _roles(route):
            continue
        inp = SMOKE[(method, path)]
        r = people.admin.request(method, path.format(**inp.get("path", {})), headers=WEB,
                                 json=inp.get("json"), params=inp.get("params"))
        for marker in STUDENT_MARKERS:
            assert marker not in r.text, (method, path)
    for method, path, route in _routes():
        if _roles(route) == {"student"}:
            inp = SMOKE[(method, path)]
            r = people.admin.request(method, path.format(**inp.get("path", {})), headers=WEB,
                                     json=inp.get("json"), params=inp.get("params"))
            assert r.status_code == 403, (method, path)


@needs_mysql
def test_app_never_calls_uw(people, monkeypatch):
    """Every route, signed in as its role, with the network guard from tests/conftest.py on.
    Any connection outside the MySQL test database raises inside the request."""
    attempts: list[object] = []
    guarded = socket.socket.connect

    def spy(self, address):  # noqa: ANN001, ANN202
        try:
            return guarded(self, address)
        except RuntimeError:
            attempts.append(address)
            raise

    monkeypatch.setattr(socket.socket, "connect", spy)
    from app.main import startup_cleanup

    app = create_app(settings(), startup=startup_cleanup)  # the app starts as in production
    from fastapi.testclient import TestClient

    with TestClient(app) as anon:
        callers = {None: anon, "student": people.a, "admin": people.admin}
        for (method, path), inp in sorted(SMOKE.items(), key=lambda kv: kv[0][1]):
            if path == "/api/auth/signout":
                continue  # would end the shared student session; it touches only MySQL
            c = callers[inp["role"]]
            r = c.request(method, path.format(**inp.get("path", {})), headers=WEB,
                          json=inp.get("json"), params=inp.get("params"))
            assert r.status_code < 500, (method, path, r.text)
    with client() as c:
        assert c.post("/api/auth/signout", headers=WEB).status_code == 401
    assert attempts == []
