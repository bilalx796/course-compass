"""Runs only where MySQL is reachable: the CI service, or the docker compose database."""

import os
import time

import pytest

from app.db import db_ping

pytestmark = pytest.mark.skipif(
    not os.environ.get("MYSQL_HOST"), reason="needs MySQL (set MYSQL_HOST)"
)


def test_db_ping_reaches_mysql() -> None:
    # The CI service container can take a while to accept connections.
    deadline = time.monotonic() + 90
    while not db_ping():
        if time.monotonic() > deadline:
            pytest.fail("MySQL did not answer within 90 s")
        time.sleep(2)
