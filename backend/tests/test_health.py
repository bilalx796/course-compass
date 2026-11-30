from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import get_db_ping
from app.main import create_app


def _settings(app_env: str = "prod") -> Settings:
    return Settings(
        app_env=app_env,
        public_host="",
        model_provider="mock",
        mysql_host="unused",
        mysql_port=3306,
        mysql_user="unused",
        mysql_password="",
        mysql_database="unused",
    )


def _client(db_up: bool, app_env: str = "prod") -> Iterator[TestClient]:
    app = create_app(_settings(app_env), startup=None)
    app.dependency_overrides[get_db_ping] = lambda: (lambda: db_up)
    with TestClient(app) as client:  # runs the lifespan, so start-up is done
        yield client


@pytest.fixture
def client() -> Iterator[TestClient]:
    yield from _client(db_up=True)


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_health_503_when_database_down() -> None:
    for client in _client(db_up=False):
        resp = client.get("/api/health")
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "database_unavailable"


def test_health_503_before_start_up_finished() -> None:
    app = create_app(_settings())
    app.dependency_overrides[get_db_ping] = lambda: (lambda: True)
    client = TestClient(app)  # not used as a context manager: lifespan never ran
    resp = client.get("/api/health")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "starting"


def test_unknown_path_uses_error_format(client: TestClient) -> None:
    resp = client.get("/api/nope")
    assert resp.status_code == 404
    assert resp.json() == {"error": {"code": "not_found", "message": "Not found."}}


def test_wrong_method_uses_error_format(client: TestClient) -> None:
    resp = client.post("/api/health", headers={"X-Compass-Client": "web"})  # past the CSRF check
    assert resp.status_code == 405
    assert set(resp.json()["error"]) == {"code", "message"}


def test_openapi_only_in_dev() -> None:
    for client in _client(db_up=True, app_env="prod"):
        assert client.get("/api/openapi.json").status_code == 404
    for client in _client(db_up=True, app_env="dev"):
        assert client.get("/api/openapi.json").status_code == 200
