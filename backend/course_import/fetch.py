"""`fetch`: download, clean and merge course data into `snapshot.json` (docs/spec.md, Course data
import → Commands, Paging, Turning hits into courses). Runs on a laptop only.

Every stop raises `FetchError` before anything is written.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from catalog import DATA_DIR
from catalog.codes import CODE_PATTERN, clean_code, normalize_code, subjects
from catalog.snapshot import (
    CAPS,
    Course,
    Snapshot,
    Source,
    empty_snapshot,
    read_snapshot,
    write_snapshot,
)
from catalog.terms import is_term
from course_import.client import FetchError, UWClient, iso

BASE = "https://public.enroll.wisc.edu/api/search/v1"
PAGE_SIZE = 50
MAX_PAGES = 20
SKIP_LIMIT = 0.05
SHRINK_LIMIT = 0.80
EXTRAS = "(extra courses)"
_TAG = re.compile(r"<[^>]*>")


def default_budget(n_subjects: int, n_extras: int) -> int:
    """About 2× the pages a subject really needs, plus one per extra code."""
    return 1 + 8 * n_subjects + n_extras


@dataclass
class Summary:
    attempts: int = 0
    cache_hits: int = 0
    added: Counter = field(default_factory=Counter)
    changed: Counter = field(default_factory=Counter)
    deactivated: Counter = field(default_factory=Counter)
    reactivated: Counter = field(default_factory=Counter)
    superseded: list[str] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)  # reason → hits
    truncated: Counter = field(default_factory=Counter)  # field → values
    dropped_codes: int = 0
    not_found: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"attempts sent: {self.attempts}; answered from the cache: {self.cache_hits}"]
        for name in sorted(set(self.added) | set(self.changed) | set(self.deactivated)
                           | set(self.reactivated)):
            out.append(f"{name}: added {self.added[name]}, changed {self.changed[name]}, "
                       f"made inactive {self.deactivated[name]}, made active again "
                       f"{self.reactivated[name]}")
        out += [f"superseded: {c}" for c in self.superseded]
        out += [f"skipped {n} hits: {reason}" for reason, n in sorted(self.skipped.items())]
        out += [f"truncated {n} {name} values" for name, n in sorted(self.truncated.items())]
        if self.dropped_codes:
            out.append(f"dropped {self.dropped_codes} invalid cross-listed codes")
        out += [f"not found: {c}" for c in self.not_found]
        return out


# --- step 1: check each hit -----------------------------------------------------------------


def _number(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and \
        abs(round(x * 10) - x * 10) < 1e-9


def _codes(hit: dict) -> list[str]:
    number = hit["catalogNumber"]
    subjects_ = hit.get("allCrossListedSubjects") or [hit["subject"]]
    out = []
    for s in subjects_:
        short = s.get("shortDescription") if isinstance(s, dict) else None
        if isinstance(short, str) and short.strip():
            out.append(clean_code(f"{short} {number}"))
    return sorted(set(out))


def check_hit(hit: Any) -> str | None:
    """The reason to skip this hit, or None. Exactly the snapshot validation rules, one hit at a
    time, so a hit that passes can never make validation fail later."""
    if not isinstance(hit, dict):
        return "not an object"
    if not re.fullmatch(r"\d{6}", str(hit.get("courseId", ""))) or \
            not isinstance(hit.get("courseId"), str):
        return "bad courseId"
    if not is_term(hit.get("termCode")):
        return "bad termCode"
    if not isinstance(hit.get("catalogNumber"), str) or \
            not re.fullmatch(r"\d{1,3}", hit["catalogNumber"]):
        return "bad catalogNumber"
    designation = hit.get("courseDesignation")
    if not isinstance(designation, str) or normalize_code(designation) is None:
        return "bad courseDesignation"
    subject = hit.get("subject")
    if not isinstance(subject, dict) or not str(subject.get("shortDescription") or "").strip():
        return "missing subject.shortDescription"
    if not isinstance(hit.get("title"), str) or not clean_text(hit["title"]):
        return "missing title"
    lo, hi = hit.get("minimumCredits"), hit.get("maximumCredits")
    if not (_number(lo) and _number(hi) and 0 <= lo <= hi <= 99.9 and hi > 0):
        return "bad credits"
    codes = _codes(hit)
    if not codes or not CODE_PATTERN.match(codes[0]):
        return "bad primary code"
    return None


# --- steps 4–5: map and clean ---------------------------------------------------------------


def clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = _TAG.sub(" ", value)
    return " ".join(html.unescape(text).split())


def capped(value: Any, name: str, summary: Summary) -> str | None:
    text = clean_text(value)
    if not text:
        return None
    cap = CAPS[name]
    if len(text) > cap:
        summary.truncated[name] += 1
        text = text[: cap - 1] + "…"
    return text


def _attribute(value: Any) -> dict | None:
    if isinstance(value, dict) and isinstance(value.get("code"), str) and \
            isinstance(value.get("description"), str):
        return {"code": value["code"], "label": value["description"]}
    return None


def to_course(hit: dict, fetched_at: str, summary: Summary) -> Course:
    codes = _codes(hit)
    valid = [c for c in codes if CODE_PATTERN.match(c)]
    summary.dropped_codes += len(codes) - len(valid)
    offered = capped(hit.get("typicallyOffered"), "typically_offered", summary)
    if offered is not None and offered.lower() == "not applicable":
        offered = None
    levels = hit.get("levels")
    breadths = hit.get("breadths") if isinstance(hit.get("breadths"), list) else []
    last = hit.get("lastTaught")
    return Course(
        course_id=hit["courseId"],
        codes=[{"code": c, "subject_short": c.rpartition(" ")[0],
                "catalog_number": c.rpartition(" ")[2], "is_primary": c == valid[0]}
               for c in valid],
        title=capped(hit["title"], "title", summary) or "",
        credits_min=hit["minimumCredits"],
        credits_max=hit["maximumCredits"],
        description=capped(hit.get("description"), "description", summary),
        requisites_text=capped(hit.get("enrollmentPrerequisites"), "requisites_text", summary),
        typically_offered=offered,
        breadths=[a for a in map(_attribute, breadths) if a],
        level=_attribute(levels[0]) if isinstance(levels, list) and levels else None,
        gen_ed=_attribute(hit.get("coreGeneralEducation")),
        ls_credit=_attribute(hit.get("lettersAndScienceCredits")),
        repeatable=hit.get("repeatable") == "Y",
        last_taught_term=last if is_term(last) else None,
        source_term=hit["termCode"],
        active=True,
        fetched_at=fetched_at,
    )


# --- paging ---------------------------------------------------------------------------------


def _search_body(query: str, filters: list, page: int, sort: str) -> dict:
    return {"selectedTerm": "0000", "queryString": query, "filters": filters, "page": page,
            "pageSize": PAGE_SIZE, "sortOrder": sort}


def _envelope(data: Any, what: str) -> list:
    if not isinstance(data, dict) or not isinstance(data.get("found"), int) or \
            isinstance(data.get("found"), bool) or not isinstance(data.get("hits"), list):
        raise FetchError(f"{what}: the response envelope has changed")
    return data["hits"]


def fetch_subject(client: UWClient, short: str, enroll_code: str) -> list:
    hits: list = []
    seen: set[tuple] = set()
    for page in range(1, MAX_PAGES + 2):
        if page > MAX_PAGES:
            raise FetchError(f"{short}: a 21st page would be requested")
        body = _search_body("*", [{"term": {"subject.subjectCode": enroll_code}}], page, "SUBJECT")
        data = client.post(BASE, body)
        page_hits = _envelope(data, f"{short} page {page}")
        keys = {(h.get("courseId"), h.get("termCode")) for h in page_hits if isinstance(h, dict)}
        if page_hits and keys <= seen:
            raise FetchError(f"{short}: page {page} repeats earlier pages")
        seen |= keys
        hits += page_hits
        if not page_hits or len(page_hits) < PAGE_SIZE or len(hits) >= data["found"]:
            return hits
    raise AssertionError("unreachable")  # pragma: no cover


def fetch_extra(client: UWClient, code: str) -> list:
    data = client.post(BASE, _search_body(code, [], 1, "SCORE"))
    hits = _envelope(data, f"extra {code}")
    # A search returns other courses too; keep only the ones that carry this code.
    return [h for h in hits if check_hit(h) is None and code in _codes(h)]


# --- the run --------------------------------------------------------------------------------


def read_extras(data_dir: Path) -> list[str]:
    raw = json.loads((data_dir / "extra_courses.json").read_text())["codes"]
    tracked = {s["short"] for s in subjects()}
    out = []
    for code in raw:
        if not isinstance(code, str) or not CODE_PATTERN.match(code):
            raise FetchError(f"extra_courses.json: {code!r} does not match CODE_PATTERN")
        if code.rpartition(" ")[0] in tracked:
            raise FetchError(f"extra_courses.json: {code} is in an imported subject; "
                             "remove it from extra_courses.json")
        out.append(code)
    return out


def plan(requested: list[str] | None, no_extras: bool, data_dir: Path) -> tuple[list[dict],
                                                                                list[str]]:
    by_short = {s["short"]: s for s in subjects()}
    if requested:
        unknown = [s for s in requested if s not in by_short]
        if unknown:
            raise FetchError(f"not in subjects.json: {', '.join(unknown)}")
        chosen = [by_short[s] for s in requested]
    else:
        chosen = list(subjects())
    extras = [] if (requested or no_extras) else read_extras(data_dir)
    return chosen, extras


def tracked_subjects(course: Course) -> set[str]:
    imported = {s["short"] for s in subjects()}
    return {c.subject_short for c in course.codes} & imported


def run_fetch(
    client: UWClient,
    *,
    requested: list[str] | None = None,
    no_extras: bool = False,
    allow_shrink: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    data_dir: Path = DATA_DIR,
) -> Summary:
    chosen, extras = plan(requested, no_extras, data_dir)
    summary = Summary()
    stamp = iso(now())

    # Steps 2–3: check the subjects, then page through them and fetch the extras.
    agg = client.get(f"{BASE}/aggregate")
    listed = {s.get("subjectCode"): s.get("formalDescription")
              for s in (agg.get("subjects", {}).get("0000", []) if isinstance(agg, dict) else [])
              if isinstance(s, dict)}
    for s in chosen:
        if listed.get(s["enroll_code"]) != s["formal"]:
            raise FetchError(f"/aggregate: subject {s['enroll_code']} is not "
                             f"{s['formal']!r} (got {listed.get(s['enroll_code'])!r})")
    raw: dict[str, list] = {s["short"]: fetch_subject(client, s["short"], s["enroll_code"])
                            for s in chosen}
    for code in extras:
        found = fetch_extra(client, code)
        if not any(check_hit(h) is None for h in found):
            summary.not_found.append(code)
        raw.setdefault(EXTRAS, []).extend(found)

    # Step 1 per group, with the 5% skip threshold.
    good: list[dict] = []
    for group, hits in raw.items():
        reasons = [check_hit(h) for h in hits]
        bad = [r for r in reasons if r is not None]
        summary.skipped.update(bad)
        if hits and len(bad) / len(hits) > SKIP_LIMIT:
            raise FetchError(f"{group}: {len(bad)} of {len(hits)} hits failed the checks; "
                             "the API format has probably changed")
        good += [h for h, r in zip(hits, reasons, strict=True) if r is None]

    # Step 2: one course per courseId, from the highest termCode (ties: smallest designation).
    by_id: dict[str, list[dict]] = defaultdict(list)
    for h in good:
        by_id[h["courseId"]].append(h)
    fetched = {
        cid: to_course(min(hits, key=lambda h: (-int(h["termCode"]),
                                                normalize_code(h["courseDesignation"]) or "")),
                       stamp, summary)
        for cid, hits in by_id.items()
    }

    return merge_and_write(client, fetched, summary, source="enroll", stamp=stamp,
                           fetched_subjects={s["short"] for s in chosen},
                           extras_fetched=bool(extras), allow_shrink=allow_shrink,
                           data_dir=data_dir)


def merge_and_write(client: UWClient, fetched: dict[str, Course], summary: Summary, *,
                    source: Source, stamp: str, fetched_subjects: set[str],
                    extras_fetched: bool, allow_shrink: bool, data_dir: Path) -> Summary:
    """Steps 5–8, shared by both sources: merge, the duplicate-code rule, the shrink guard,
    validation and the write. A snapshot from the other source is not merged: the run starts
    from an empty one, with no shrink guard."""
    path = data_dir / "snapshot.json"
    old = read_snapshot(path, ("enroll", "guide")) if path.exists() else empty_snapshot(source)
    if old.source != source:
        old = empty_snapshot(source)
    old_by_id = {c.course_id: c for c in old.courses}
    merged: dict[str, Course] = {}
    for c in old.courses:
        if c.course_id in fetched:
            continue
        tracked = tracked_subjects(c)
        gone = (tracked and tracked <= fetched_subjects) or (not tracked and extras_fetched)
        merged[c.course_id] = c.model_copy(update={"active": False}) if c.active and gone else c
    merged.update(fetched)

    # Step 6: a code held by two active courses stays with the newer one.
    holders: dict[str, list[Course]] = defaultdict(list)
    for c in merged.values():
        if c.active:
            for code in c.codes:
                holders[code.code].append(c)
    for code, courses in sorted(holders.items()):
        if len(courses) < 2:
            continue
        courses = sorted(courses, key=lambda c: c.source_term or "", reverse=True)
        if courses[0].source_term == courses[1].source_term:
            fix = ("re-run a full fetch" if source == "guide" else "resolve it by hand")
            raise FetchError(f"{code} belongs to {courses[0].course_id} and {courses[1].course_id}"
                             f", both from term {courses[0].source_term}; {fix}")
        for loser in courses[1:]:
            if merged[loser.course_id].active:
                merged[loser.course_id] = merged[loser.course_id].model_copy(
                    update={"active": False})
                summary.superseded.append(f"{loser.course_id} ({code}), replaced by "
                                          f"{courses[0].course_id}")

    # Counts, from the old and final states.
    for cid, c in merged.items():
        groups = sorted(tracked_subjects(c)) or [EXTRAS]
        before = old_by_id.get(cid)
        for g in groups:
            if before is None:
                summary.added[g] += c.active
            elif before.active and not c.active:
                summary.deactivated[g] += 1
            elif not before.active and c.active:
                summary.reactivated[g] += 1
            elif cid in fetched and _content(before) != _content(c):
                summary.changed[g] += 1

    # Step 7: the shrink guard, on the final active counts.
    for s in fetched_subjects:
        before_n = sum(1 for c in old.courses if c.active and s in tracked_subjects(c))
        after_n = sum(1 for c in merged.values() if c.active and s in tracked_subjects(c))
        if before_n and after_n < SHRINK_LIMIT * before_n and not allow_shrink:
            raise FetchError(f"{s}: active courses would drop from {before_n} to {after_n}; "
                             "pass --allow-shrink if that is real")

    # Step 8: validate and write.
    snapshot = Snapshot(schema_version=1, source=source, fetched_at=stamp,
                        subjects={**old.subjects, **{s: stamp for s in fetched_subjects}},
                        courses=list(merged.values()))
    write_snapshot(path, snapshot)
    summary.attempts, summary.cache_hits = client.attempts, client.cache_hits
    return summary


def _content(c: Course) -> dict:
    d = c.model_dump()
    d.pop("fetched_at")
    return d
