"""Network guard for every test (docs/spec.md, Course data import → Import tests).

The only connections allowed are Unix sockets and the MySQL test database (`MYSQL_HOST`, resolved
to IPs, because `connect()` receives IPs). Anything else, such as a real request to wisc.edu or to a
model API, fails the test. This also covers asyncio, whose `sock_connect` calls these methods.
"""

from __future__ import annotations

import os
import socket

import pytest

_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _allowed_pairs() -> set[tuple[str, int]]:
    host = os.environ.get("MYSQL_HOST")
    if not host:
        return set()
    port = int(os.environ.get("MYSQL_PORT", "3306"))
    return {(info[4][0], port) for info in socket.getaddrinfo(host, port)}


def pytest_configure(config: pytest.Config) -> None:
    allowed = _allowed_pairs()

    def check(sock: socket.socket, address: object) -> None:
        if sock.family == socket.AF_UNIX:
            return
        if isinstance(address, tuple) and (address[0], address[1]) in allowed:
            return
        raise RuntimeError(f"network guard: tests may not connect to {address!r}")

    def connect(self: socket.socket, address: object) -> None:
        check(self, address)
        return _real_connect(self, address)

    def connect_ex(self: socket.socket, address: object) -> int:
        check(self, address)
        return _real_connect_ex(self, address)

    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
