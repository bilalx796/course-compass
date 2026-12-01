"""Access tests (docs/spec.md, Roles and access control → Access tests). All accounts are
synthetic.

Rows still to come with their endpoints: "Cross-user" (plans and record entries) and "Admin sees
no student data" (admin routes).
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.auth import current_user
from app.db import get_engine
from app.main import create_app
from app.users import utcnow

from .conftest import PASSWORD, WEB, make_admin, make_client, needs_mysql, settings, signup

# Routes that need no role: sign-up, sign-in, health and demo accounts. Sign-out needs only
# current_user.
ALLOW_LIST = {"/api/auth/signup", "/api/auth/signin", "/api/health", "/api/demo-accounts"}
SIGNED_IN_ONLY = {"/api/auth/signout"}


def _calls(dependant) -> list:
    out = []
    for d in dependant.dependencies:
        out.append(d.call)
        out += _calls(d)
    return out


def _roles(route: APIRoute) -> set[str]:
    roles: set[str] = set()
    for call in _calls(route.dependant):
        roles |= set(getattr(call, "compass_roles", ()))
    return roles


def iter_api_routes(routes) -> list[APIRoute]:  # noqa: ANN001
    """Every APIRoute, including those inside included routers. FastAPI 0.165 wraps each
    `include_router` in an `_IncludedRouter`, so `app.routes` alone holds no APIRoutes."""
    out: list[APIRoute] = []
    for r in routes:
        if isinstance(r, APIRoute):
            out.append(r)
        elif getattr(r, "original_router", None) is not None:
            out += iter_api_routes(r.original_router.routes)
    return out


def api_routes() -> list[APIRoute]:
    app = create_app(settings(), startup=None)
    routes = [r for r in iter_api_routes(app.routes) if r.path.startswith("/api/")]
    assert any(r.path == "/api/me" for r in routes), \
        "the route walk found nothing; check FastAPI's route types"
    return routes


# --- Route coverage (no database) -----------------------------------------------------------


def test_every_route_declares_a_role():
    missing = []
    for r in api_routes():
        if r.path in ALLOW_LIST:
            continue
        if r.path in SIGNED_IN_ONLY:
            assert current_user in _calls(r.dependant), r.path
            continue
        if not _roles(r):
            missing.append(f"{sorted(r.methods)} {r.path}")
    assert missing == []


def test_csrf_header_is_required_on_writes():
    c = TestClient(create_app(settings(), startup=None))
    r = c.post("/api/auth/signin", json={"username": "x", "password": "y"})
    assert (r.status_code, r.json()["error"]["code"]) == (403, "forbidden")
    r = c.post("/api/auth/signin", json={"username": "x", "password": "y"},
               headers={"X-Compass-Client": "evil"})
    assert r.status_code == 403


# --- Role matrix ----------------------------------------------------------------------------


@needs_mysql
def test_role_matrix(clean: None):
    with make_client() as anon:
        for r in api_routes():
            if r.path in ALLOW_LIST:
                continue
            for method in r.methods:
                assert anon.request(method, r.path, headers=WEB, json={}).status_code == 401, \
                    (method, r.path)

    make_admin("synthetic_admin")
    with make_client() as student, make_client() as admin:
        assert signup(student, "synthetic_student").status_code == 201
        assert admin.post("/api/auth/signin", headers=WEB, json={
            "username": "synthetic_admin", "password": PASSWORD + "-admin"}).status_code == 200
        for r in api_routes():
            roles = _roles(r)
            if r.path in ALLOW_LIST or r.path in SIGNED_IN_ONLY:
                continue
            for method in r.methods:
                for who, c in (("student", student), ("admin", admin)):
                    status = c.request(method, r.path, headers=WEB, json={}).status_code
                    if who in roles:
                        assert status not in (401, 403), (who, method, r.path, status)
                    else:
                        assert status == 403, (who, method, r.path, status)


# --- Sign-up and sign-in --------------------------------------------------------------------


@needs_mysql
def test_signup_signs_in_and_me_works(client: TestClient):
    r = signup(client, "Synthetic_One")
    assert r.status_code == 201
    assert r.json() == {"id": r.json()["id"], "username": "synthetic_one", "role": "student",
                        "declared_programs": [], "is_demo": False}
    assert client.get("/api/me").json()["username"] == "synthetic_one"


@needs_mysql
def test_signup_rules(client: TestClient):
    assert signup(client, "ab").status_code == 422  # too short
    r = signup(client, "synthetic_two", "short")
    assert (r.status_code, set(r.json()["error"]["fields"])) == (422, {"password"})
    assert signup(client, "synthetic_two", "synthetic_two").status_code == 422  # = username
    assert signup(client, "synthetic_two").status_code == 201
    with make_client() as other:
        r = signup(other, "SYNTHETIC_TWO")
        assert (r.status_code, r.json()["error"]["message"]) == (409, "That username is taken.")


@needs_mysql
def test_signin_errors_are_the_same_for_unknown_users(client: TestClient):
    signup(client, "synthetic_three")
    with make_client() as c:
        wrong = c.post("/api/auth/signin", headers=WEB,
                       json={"username": "synthetic_three", "password": "not-the-password"})
        unknown = c.post("/api/auth/signin", headers=WEB,
                         json={"username": "nobody_here", "password": "not-the-password"})
        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json()
        assert wrong.json()["error"]["message"] == "Wrong username or password."


@needs_mysql
def test_cookie_flags(clean: None):
    with make_client("prod") as c:
        header = signup(c, "synthetic_cookie").headers["set-cookie"].lower()
        for flag in ("httponly", "samesite=lax", "path=/", "max-age=604800", "secure"):
            assert flag in header
    with make_client("dev") as c:
        assert "secure" not in signup(c, "synthetic_cookie2").headers["set-cookie"].lower()


# --- Sessions -------------------------------------------------------------------------------


@needs_mysql
def test_signin_issues_a_new_token_each_time(client: TestClient):
    signup(client, "synthetic_four")
    tokens = set()
    for _ in range(2):
        with make_client() as c:
            r = c.post("/api/auth/signin", headers=WEB,
                       json={"username": "synthetic_four", "password": PASSWORD})
            assert r.status_code == 200
            tokens.add(c.cookies["cc_session"])
    assert len(tokens) == 2


@needs_mysql
def test_signout_then_reuse_is_signed_out(client: TestClient):
    signup(client, "synthetic_five")
    token = client.cookies["cc_session"]
    assert client.post("/api/auth/signout", headers=WEB).status_code == 204
    with make_client() as c:
        c.cookies.set("cc_session", token)
        assert c.get("/api/me").status_code == 401


@needs_mysql
def test_expired_session_is_signed_out(client: TestClient):
    signup(client, "synthetic_six")
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE sessions SET expires_at = :t"),
                     {"t": utcnow() - timedelta(seconds=1)})
    assert client.get("/api/me").status_code == 401


@needs_mysql
def test_role_is_read_on_every_request(client: TestClient):
    signup(client, "synthetic_seven")
    assert client.put("/api/me/declared-programs", headers=WEB, json={"names": []}).status_code \
        == 200
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE users SET role = 'admin' WHERE username = 'synthetic_seven'"))
    assert client.put("/api/me/declared-programs", headers=WEB,
                      json={"names": []}).status_code == 403


# --- Profile --------------------------------------------------------------------------------


@needs_mysql
def test_declared_programs(client: TestClient):
    signup(client, "synthetic_eight")
    put = lambda names: client.put("/api/me/declared-programs", headers=WEB,  # noqa: E731
                                   json={"names": names})
    r = put(["Computer Sciences major", "Statistics certificate"])
    assert (r.status_code, r.json()["declared_programs"]) == (
        200, ["Computer Sciences major", "Statistics certificate"])
    assert put(["Astronomy major"]).status_code == 422
    assert put(["Computer Sciences major"] * 2).status_code == 422
    assert put(["Computer Sciences major", "Mathematics major", "Statistics major",
                "Other major"]).status_code == 422
    names = client.get("/api/program-names").json()
    assert len(names) == 13 and all(n["slug"] is None for n in names)  # nothing published yet


# --- Limits ---------------------------------------------------------------------------------


@needs_mysql
def test_eleventh_failed_signin_is_refused_even_with_the_right_password(client: TestClient):
    signup(client, "synthetic_nine")
    with make_client() as c:
        for i in range(10):
            r = c.post("/api/auth/signin", headers={**WEB, "X-Real-IP": f"10.0.0.{i}"},
                       json={"username": "synthetic_nine", "password": "wrong-password"})
            assert r.status_code == 401
        r = c.post("/api/auth/signin", headers={**WEB, "X-Real-IP": "10.0.1.1"},
                   json={"username": "synthetic_nine", "password": PASSWORD})
        assert (r.status_code, r.json()["error"]["message"]) == (
            429, "Too many attempts; try again later.")


@needs_mysql
def test_signin_attempts_and_signups_per_ip(client: TestClient):
    with make_client() as c:
        ip = {**WEB, "X-Real-IP": "10.9.9.9"}
        for i in range(30):
            c.post("/api/auth/signin", headers=ip,
                   json={"username": f"nobody_{i}", "password": "wrong-password"})
        assert c.post("/api/auth/signin", headers=ip,
                      json={"username": "nobody_x", "password": "x" * 10}).status_code == 429
    with make_client() as c:
        ip = {**WEB, "X-Real-IP": "10.8.8.8"}
        codes = [c.post("/api/auth/signup", headers=ip, json={
            "username": f"synthetic_ip_{i}", "password": PASSWORD}).status_code for i in range(6)]
        assert codes == [201] * 5 + [429]


@pytest.mark.parametrize("password", ["short-pw-1", "x" * 11])
def test_create_admin_needs_twelve_characters(password):
    from app.users import create_admin

    with pytest.raises(ValueError):
        create_admin(None, "synthetic_admin", password)  # type: ignore[arg-type]
