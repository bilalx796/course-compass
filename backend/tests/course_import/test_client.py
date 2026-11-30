"""UWClient's request limits (docs/spec.md, Course data import → Request limits; Import tests).
No test sends a real request or actually waits."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest

from course_import.client import BudgetExceeded, FetchError

from .fakes import NOW, FakeEnroll, FakeTime, client

URL = "https://public.enroll.wisc.edu/api/search/v1"
AGG = URL + "/aggregate"


def responses(*items):
    """A server answering with these items in turn (status, headers?) or a full Response."""
    queue = list(items)

    def override(request, body):
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, httpx.Response):
            return item
        if isinstance(item, Exception):
            raise item
        status, headers = item if isinstance(item, tuple) else (item, {})
        return httpx.Response(status, json={"found": 0, "hits": [], "success": True},
                              headers=headers)

    return FakeEnroll(override=override)


def test_budget_stops_before_sending():
    server, time = FakeEnroll(), FakeTime()
    c = client(server, time, max_requests=5)
    for _ in range(5):
        c.get(AGG + "?n=" + str(_))
    with pytest.raises(BudgetExceeded):
        c.get(AGG + "?n=6")
    assert len(server.requests) == 5


def test_every_gap_is_at_least_one_second_retries_included():
    server, time = responses(503, 503, 200, 200), FakeTime()
    c = client(server, time)
    starts = []
    real = server.handler

    def stamped(request):
        starts.append(time.t)
        return real(request)

    c._http._transport = httpx.MockTransport(stamped)
    c.get(AGG)
    c.get(AGG + "?2")
    assert all(b - a >= 1.0 for a, b in zip(starts, starts[1:], strict=False))
    assert len(starts) == 4


def test_429_forever_waits_2_then_4_then_stops():
    server, time = responses(429), FakeTime()
    c = client(server, time)
    with pytest.raises(FetchError):
        c.get(AGG)
    assert len(server.requests) == 3
    assert time.sleeps == [2.0, 4.0]


def test_retry_after_seconds_is_used():
    server, time = responses((429, {"Retry-After": "7"}), 200), FakeTime()
    client(server, time).get(AGG)
    assert time.sleeps == [7.0]


def test_non_integer_retry_after_is_ignored():
    server, time = responses((503, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}), 200), \
        FakeTime()
    client(server, time).get(AGG)
    assert time.sleeps == [2.0]


def test_retry_after_over_60_stops_at_once():
    server, time = responses((429, {"Retry-After": "120"})), FakeTime()
    with pytest.raises(FetchError):
        client(server, time).get(AGG)
    assert len(server.requests) == 1


def test_503_then_200_continues():
    server, time = responses(503, 200), FakeTime()
    assert client(server, time).get(AGG)["found"] == 0
    assert len(server.requests) == 2


def test_timeouts_and_connection_errors_are_retried():
    server, time = responses(httpx.ReadTimeout("slow"), httpx.ConnectError("down"), 200), \
        FakeTime()
    client(server, time).get(AGG)
    assert len(server.requests) == 3


@pytest.mark.parametrize("status", [404, 400, 301, 302])
def test_other_4xx_and_any_3xx_stop_at_once(status):
    headers = {"Location": "https://example.com/"} if status in (301, 302) else {}
    server, time = responses((status, headers)), FakeTime()
    with pytest.raises(FetchError):
        client(server, time).get(AGG)
    assert len(server.requests) == 1  # the redirect is not followed


@pytest.mark.parametrize("url", ["https://example.com/api", "http://public.enroll.wisc.edu/x",
                                 "https://public.enroll.wisc.edu:8443/x",
                                 "https://evil.wisc.edu.example.com/"])
def test_disallowed_urls_raise_before_sending(url):
    server, time = FakeEnroll(), FakeTime()
    with pytest.raises(FetchError):
        client(server, time).get(url)
    assert server.requests == []


def test_invalid_json_and_success_false_stop():
    for bad in (httpx.Response(200, content=b"<html>"),
                httpx.Response(200, json={"success": False, "message": "no"})):
        server, time = responses(bad), FakeTime()
        with pytest.raises(FetchError):
            client(server, time).get(AGG)


def test_response_over_5_mb_stops():
    big = httpx.Response(200, content=b'{"x": "' + b"a" * (5 * 1024 * 1024) + b'"}')
    server, time = responses(big), FakeTime()
    with pytest.raises(FetchError):
        client(server, time).get(AGG)


def test_user_agent_names_the_project_not_a_person():
    server, time = FakeEnroll(), FakeTime()
    seen = []
    real = server.handler

    def capture(request):
        seen.append(request.headers["user-agent"])
        return real(request)

    c = client(server, time)
    c._http._transport = httpx.MockTransport(capture)
    c.get(AGG)
    assert seen == ["CourseCompass/0.1 (UW-Madison student course project)"]


def test_cache_answers_within_7_days_and_refresh_skips_it(tmp_path):
    server, time = FakeEnroll(), FakeTime()
    c = client(server, time, cache_dir=tmp_path)
    c.get(AGG)
    again = client(server, time, cache_dir=tmp_path)
    again.get(AGG)
    assert (len(server.requests), again.attempts, again.cache_hits) == (1, 0, 1)
    client(server, time, cache_dir=tmp_path, refresh=True).get(AGG)
    assert len(server.requests) == 2

    late = client(server, time, cache_dir=tmp_path)
    late.now = lambda: NOW + timedelta(days=7, seconds=1)
    late.get(AGG)
    assert len(server.requests) == 3
