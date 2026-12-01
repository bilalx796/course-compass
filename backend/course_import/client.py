"""`UWClient`: every request to a wisc.edu host (docs/spec.md, Course data import → Request
limits). The only backend file that imports an HTTP client.

An *attempt* is one HTTP send; a *request* is one logical call of up to 3 attempts. Anything that
"stops the run" raises `FetchError`, and `fetch` then writes nothing.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from catalog import DATA_DIR

ALLOWED_HOSTS = {"public.enroll.wisc.edu", "guide.wisc.edu"}
USER_AGENT = "CourseCompass/0.1 (UW-Madison student course project)"
GAP_S = 1.0
RETRY_WAITS_S = (2.0, 4.0)
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_S = 60
MAX_BYTES = 5 * 1024 * 1024
CACHE_DAYS = 7
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class FetchError(Exception):
    """Stops the run: non-zero exit, reason printed, snapshot not written."""


class BudgetExceeded(FetchError):
    pass


def iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime(TIME_FORMAT)


def cache_key(method: str, url: str, body: Any) -> str:
    text = "" if body is None else json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{method}\n{url}\n{text}".encode()).hexdigest()


class _Retry(Exception):
    def __init__(self, reason: str, retry_after: int | None = None):
        super().__init__(reason)
        self.reason, self.retry_after = reason, retry_after


class UWClient:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,  # tests pass httpx.MockTransport
        max_requests: int = 40,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        cache_dir: Path | None = DATA_DIR / ".cache",
        refresh: bool = False,
    ):
        self.max_requests = max_requests
        self.clock, self.sleep, self.now = clock, sleep, now
        self.cache_dir, self.refresh = cache_dir, refresh
        self.attempts = 0  # sends, retries included
        self.cache_hits = 0
        self.log: list[str] = []
        self._last_end: float | None = None
        self._http = httpx.Client(
            transport=transport, timeout=httpx.Timeout(20.0), follow_redirects=False,
            verify=True, headers={"User-Agent": USER_AGENT},
        )

    def close(self) -> None:
        self._http.close()

    # --- one logical request --------------------------------------------------------------

    def get(self, url: str) -> Any:
        return self.request("GET", url, None)

    def post(self, url: str, body: Any) -> Any:
        return self.request("POST", url, body)

    def get_text(self, url: str) -> str:
        """A Guide page: 200, `text/html`, UTF-8. Cached as the HTML string."""
        return self.request("GET", url, None, html=True)

    def request(self, method: str, url: str, body: Any, *, html: bool = False) -> Any:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS or parts.port:
            raise FetchError(f"refusing a request to {url}: only https://{sorted(ALLOWED_HOSTS)}")
        cached = self._cached(method, url, body)
        if cached is not None:
            self.cache_hits += 1
            return cached

        for attempt in range(1 + len(RETRY_WAITS_S)):
            try:
                data = self._attempt(method, url, body, html=html)
            except _Retry as exc:
                if attempt == len(RETRY_WAITS_S):
                    raise FetchError(f"{method} {url} failed after 3 attempts: {exc.reason}") \
                        from exc
                wait = RETRY_WAITS_S[attempt] if exc.retry_after is None else exc.retry_after
                self.sleep(max(wait, GAP_S))
                continue
            self._save(method, url, body, data)
            return data
        raise AssertionError("unreachable")  # pragma: no cover

    # --- one attempt ----------------------------------------------------------------------

    def _attempt(self, method: str, url: str, body: Any, *, html: bool = False) -> Any:
        if self.attempts >= self.max_requests:
            raise BudgetExceeded(f"budget of {self.max_requests} attempts used up")
        if self._last_end is not None:
            waited = self.clock() - self._last_end
            if waited < GAP_S:
                self.sleep(GAP_S - waited)
        self.attempts += 1
        self.log.append(f"attempt {self.attempts}: {method} {url}")
        try:
            response = self._http.request(method, url, json=body)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise _Retry(type(exc).__name__) from exc
        finally:
            self._last_end = self.clock()

        status = response.status_code
        if status in RETRYABLE_STATUS:
            retry_after = None
            if status in (429, 503):
                header = response.headers.get("retry-after", "")
                if header.isdigit():
                    if int(header) > MAX_RETRY_AFTER_S:
                        raise FetchError(f"{url}: Retry-After {header} s is over 60 s")
                    retry_after = int(header)
            raise _Retry(f"HTTP {status}", retry_after)
        if status != 200:
            raise FetchError(f"{method} {url}: HTTP {status}")  # other 4xx, any 3xx
        if len(response.content) > MAX_BYTES:
            raise FetchError(f"{url}: response is over 5 MB")
        if html:
            if not response.headers.get("content-type", "").startswith("text/html"):
                raise FetchError(f"{url}: not an HTML page")
            try:
                return response.content.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise FetchError(f"{url}: the body is not UTF-8") from exc
        try:
            data = response.json()
        except ValueError as exc:
            raise FetchError(f"{url}: the body is not valid JSON") from exc
        if isinstance(data, dict) and data.get("success") is False:
            raise FetchError(f"{url}: success is false ({data.get('message')})")
        return data

    # --- cache ----------------------------------------------------------------------------

    def _path(self, method: str, url: str, body: Any) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"{cache_key(method, url, body)}.json"

    def _cached(self, method: str, url: str, body: Any) -> Any:
        path = self._path(method, url, body)
        if self.refresh or path is None or not path.exists():
            return None
        entry = json.loads(path.read_text())
        saved = datetime.strptime(entry["saved_at"], TIME_FORMAT).replace(tzinfo=UTC)
        if self.now() - saved < timedelta(days=CACHE_DAYS):
            return entry["response"]
        return None

    def _save(self, method: str, url: str, body: Any, data: Any) -> None:
        path = self._path(method, url, body)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"saved_at": iso(self.now()), "response": data}))
