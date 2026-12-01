"""Access tests → Expected user (docs/spec.md, API → Conventions: `X-Compass-User`).

One TestClient stands for one browser: its cookie is shared, like every tab's. Signing in as B in
the same client is "another tab signed in as someone else". All accounts are synthetic.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from .conftest import PASSWORD, WEB, make_admin, needs_mysql, signup

pytestmark = needs_mysql
HEADER = "X-Compass-User"


def _two_students(client: TestClient) -> tuple[int, int]:
    a = signup(client, "synthetic_tab_a").json()["id"]
    b = signup(client, "synthetic_tab_b").json()["id"]  # the cookie is now B's
    return a, b


def test_a_stale_tab_cannot_read_or_write(client: TestClient) -> None:
    a, b = _two_students(client)
    r = client.get("/api/record", headers={HEADER: str(a)})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "user_mismatch")
    r = client.put("/api/me/declared-programs", headers={**WEB, HEADER: str(a)},
                   json={"names": ["Other major"]})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "user_mismatch")
    assert client.get("/api/me").json()["declared_programs"] == []  # nothing was written


def test_the_right_id_or_no_header_works(client: TestClient) -> None:
    _, b = _two_students(client)
    assert client.get("/api/record", headers={HEADER: str(b)}).status_code == 200
    assert client.get("/api/record").status_code == 200
    assert client.put("/api/me/declared-programs", headers={**WEB, HEADER: str(b)},
                      json={"names": ["Other major"]}).status_code == 200


def test_me_and_signout_are_exempt(client: TestClient) -> None:
    a, b = _two_students(client)
    r = client.get("/api/me", headers={HEADER: str(a)})
    assert r.status_code == 200 and r.json()["id"] == b  # how the tab learns who it is
    assert client.post("/api/auth/signout", headers={**WEB, HEADER: str(a)}).status_code == 204


def test_no_session_is_401_before_the_header(client: TestClient) -> None:
    r = client.get("/api/record", headers={HEADER: "12345"})
    assert r.status_code == 401


def test_an_admin_session_with_a_students_id_is_409_not_403(client: TestClient) -> None:
    a = signup(client, "synthetic_tab_a").json()["id"]
    make_admin("synthetic_tab_admin")
    assert client.post("/api/auth/signin", headers=WEB, json={
        "username": "synthetic_tab_admin", "password": PASSWORD + "-admin"}).status_code == 200
    r = client.get("/api/record", headers={HEADER: str(a)})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "user_mismatch")
    assert client.get("/api/record").status_code == 403  # without the header: the role check
