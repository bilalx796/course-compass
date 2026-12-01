"""A fake Course Search & Enroll API and fake time for the import tests.

ILLUSTRATIVE ONLY: every course here is made up (ids start with 9, titles say "Illustrative").
COMP SCI 240 / MATH 240 keeps its real code shape so the cross-listing test reads naturally.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from catalog import DATA_DIR
from course_import.client import UWClient

NOW = datetime(2026, 11, 20, 18, 4, 11, tzinfo=UTC)
SUBJECTS = {"266": ("COMP SCI", "COMPUTER SCIENCES"), "600": ("MATH", "MATHEMATICS"),
            "932": ("STAT", "STATISTICS")}
CODE_OF = {short: code for code, (short, _) in SUBJECTS.items()}


class FakeTime:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def hit(course_id: str, term: str, subjects: list[str], number: str, *, own: str | None = None,
        **over: Any) -> dict:
    own = own or subjects[0]
    h = {
        "courseId": course_id, "termCode": term, "catalogNumber": number,
        "courseDesignation": f"{own} {number}",
        "subject": {"subjectCode": CODE_OF.get(own, "999"), "shortDescription": own},
        "allCrossListedSubjects": [{"subjectCode": CODE_OF.get(s, "999"), "shortDescription": s}
                                   for s in subjects],
        "title": f"Illustrative course {course_id}", "description": "Illustrative text.",
        "enrollmentPrerequisites": None, "minimumCredits": 3, "maximumCredits": 3,
        "typicallyOffered": "Fall, Spring", "breadths": [], "levels": [],
        "coreGeneralEducation": None, "lettersAndScienceCredits": None, "repeatable": "N",
        "lastTaught": "1272", "lastUpdated": 1,
    }
    h.update(over)
    return h


def sized_hits(short: str, n_courses: int, terms: list[str], start: int = 1) -> list[dict]:
    """`n_courses` × `len(terms)` hits for one subject, one hit per course per term."""
    digit = {"COMP SCI": "1", "MATH": "2", "STAT": "3"}[short]
    return [hit(f"9{digit}{i:04d}", t, [short], f"{100 + i}")
            for i in range(start, start + n_courses) for t in terms]


class FakeEnroll:
    """Serves /aggregate and paged search like the real API. `override(request, body)` may return
    an httpx.Response to inject failures."""

    def __init__(self, by_subject: dict[str, list[dict]] | None = None,
                 extra_hits: dict[str, list[dict]] | None = None,
                 override: Callable[[httpx.Request, Any], httpx.Response | None] | None = None):
        self.by_subject = by_subject or {}
        self.extra_hits = extra_hits or {}
        self.override = override
        self.requests: list[tuple[str, str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, str(request.url), body))
        if self.override:
            r = self.override(request, body)
            if r is not None:
                return r
        if request.url.path.endswith("/aggregate"):
            return httpx.Response(200, json={"terms": [], "subjects": {"0000": [
                {"subjectCode": c, "formalDescription": f, "termCode": "0000"}
                for c, (_, f) in SUBJECTS.items()]}})
        if body["filters"]:
            code = body["filters"][0]["term"]["subject.subjectCode"]
            hits = self.by_subject.get(SUBJECTS[code][0], [])
        else:
            hits = self.extra_hits.get(body["queryString"], [])
        page, size = body["page"], body["pageSize"]
        return httpx.Response(200, json={"found": len(hits), "success": True, "message": None,
                                         "hits": hits[(page - 1) * size: page * size]})


def client(server: FakeEnroll, time: FakeTime, *, max_requests: int = 40,
           cache_dir: Path | None = None, refresh: bool = False) -> UWClient:
    return UWClient(transport=httpx.MockTransport(server.handler), max_requests=max_requests,
                    clock=time.clock, sleep=time.sleep, now=lambda: NOW, cache_dir=cache_dir,
                    refresh=refresh)


def data_dir(tmp: Path, extras: list[str] | None = None, name: str = "courses") -> Path:
    """A scratch data folder with the real subjects.json and an empty snapshot (never the real
    snapshot, which holds fetched data)."""
    d = tmp / name
    d.mkdir()
    shutil.copy(DATA_DIR / "subjects.json", d / "subjects.json")
    (d / "snapshot.json").write_text(json.dumps({
        "schema_version": 1, "source": "enroll", "fetched_at": None, "subjects": {},
        "courses": []}))
    shutil.copy(DATA_DIR / "manual_courses.json", d / "manual_courses.json")
    (d / "extra_courses.json").write_text(json.dumps({"codes": extras or []}))
    return d


def snapshot(d: Path) -> dict:
    return json.loads((d / "snapshot.json").read_text())


def courses(d: Path) -> dict[str, dict]:
    return {c["course_id"]: c for c in snapshot(d)["courses"]}
