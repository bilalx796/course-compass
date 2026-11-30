"""Fixtures for the access tests: a migrated MySQL database (CI's service, or docker compose) and a
dev-mode app. All accounts are synthetic."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from alembic import command
from app.config import Settings
from app.db import db_ping, get_engine
from app.main import create_app

needs_mysql = pytest.mark.skipif(not os.environ.get("MYSQL_HOST"),
                                 reason="needs MySQL (set MYSQL_HOST)")
WEB = {"X-Compass-Client": "web"}
PASSWORD = "synthetic-pass-123"


def settings(app_env: str = "dev") -> Settings:
    env = os.environ
    return Settings(app_env=app_env, public_host="", model_provider="mock",
                    mysql_host=env.get("MYSQL_HOST", "unused"),
                    mysql_port=int(env.get("MYSQL_PORT", "3306")),
                    mysql_user=env.get("MYSQL_USER", "compass"),
                    mysql_password=env.get("MYSQL_PASSWORD", ""),
                    mysql_database=env.get("MYSQL_DATABASE", "compass"))


@pytest.fixture(scope="session")
def database() -> None:
    deadline = time.monotonic() + 90
    while not db_ping():
        if time.monotonic() > deadline:
            pytest.fail("MySQL did not answer within 90 s")
        time.sleep(2)
    backend = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(cfg, "head")


@pytest.fixture
def clean(database: None) -> Iterator[None]:
    def wipe() -> None:
        with get_engine().begin() as c:
            c.execute(text("DELETE FROM sessions"))
            c.execute(text("DELETE FROM users"))
    wipe()
    yield
    wipe()


def make_client(app_env: str = "dev") -> TestClient:
    return TestClient(create_app(settings(app_env), startup=None))


@pytest.fixture
def client(clean: None) -> Iterator[TestClient]:
    with make_client() as c:
        yield c


def signup(c: TestClient, username: str, password: str = PASSWORD):
    return c.post("/api/auth/signup", json={"username": username, "password": password},
                  headers=WEB)


def make_admin(username: str) -> None:
    from app.db import get_session
    from app.users import create_admin

    db = next(get_session())
    try:
        create_admin(db, username, PASSWORD + "-admin")
    finally:
        db.close()
