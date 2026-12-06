"""Course lookups for the API and the advisor tools (docs/spec.md, Course data import → How the
rest of the app uses course data). Matching happens in SQL; the collation makes it
case-insensitive. No UW access."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from sqlalchemy import Select, case, exists, or_, select
from sqlalchemy.orm import Session

from app.models import Course, CourseCode
from catalog.codes import normalize_code, normalize_query, split_code, subject_shorts
from catalog.terms import format_term, make_term

NOT_CHECKED = "catalog text — not checked by the engine"
NOT_CURRENT = "not in the current catalog"


def _newest_first(stmt: Select) -> Select:
    return stmt.order_by(Course.active.desc(), Course.source_term.desc(), Course.course_id)


def lookup_codes(db: Session, code: str) -> list[Course]:
    """Every course with this code: the active one first, then inactive ones, newest first."""
    stmt = select(Course).join(CourseCode).where(CourseCode.code == code)
    return list(db.execute(_newest_first(stmt)).scalars().unique())


def lookup_code(db: Session, code: str) -> Course | None:
    """The **active** course with this code, or None."""
    return db.execute(select(Course).join(CourseCode).where(
        CourseCode.code == code, Course.active.is_(True))).scalars().first()


def codes_of(db: Session, course_id: str) -> list[str]:
    """All codes of a course, primary first."""
    rows = db.execute(select(CourseCode.code, CourseCode.is_primary)
                      .where(CourseCode.course_id == course_id)).all()
    return [c for c, _ in sorted(rows, key=lambda r: (not r[1], r[0]))]


def credits_text(c: Course) -> str:
    def fmt(x: Any) -> str:
        return str(int(x)) if float(x).is_integer() else f"{float(x):g}"
    lo, hi = fmt(c.credits_min), fmt(c.credits_max)
    return lo if lo == hi else f"{lo}–{hi}"


def recency_cutoff(today: date) -> str:
    """The most recent Fall that has started, minus 40 (four academic years)."""
    fall_year = today.year if (today.month, today.day) >= (9, 1) else today.year - 1
    return f"{int(make_term('Fall', fall_year)) - 40:04d}"


def _like(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class SearchHit:
    course_id: str
    code: str  # the primary code
    title: str
    credits: str  # "3" or "1–3"
    credits_min: float
    credits_max: float
    typically_offered: str | None
    active: bool
    last_taught: str | None  # e.g. "Fall 2026"


class InvalidArgument(ValueError):
    pass


def search_courses(db: Session, query: str, subject: str | None = None, limit: int = 10, *,
                   today: date, mode: Literal["catalog", "picker"] = "catalog") -> list[SearchHit]:
    """`catalog`: the advisor's rules (active, recent). `picker`: the record screen's (no cutoff,
    inactive included)."""
    if not 1 <= len(query) <= 100 or not 1 <= limit <= 20:
        raise InvalidArgument("invalid_argument")
    q = normalize_query(query)
    sub = None
    if subject is not None:
        sub = normalize_query(subject)
        if sub not in subject_shorts():
            raise InvalidArgument("invalid_argument")

    pattern = _like(q)
    code_eq = exists().where(CourseCode.course_id == Course.course_id, CourseCode.code == q)
    code_starts = exists().where(CourseCode.course_id == Course.course_id,
                                 CourseCode.code.like(f"{pattern}%", escape="\\"))
    in_title = Course.title.like(f"%{pattern}%", escape="\\")
    in_description = Course.description.like(f"%{pattern}%", escape="\\")
    rank = case((code_eq, 1), (code_starts, 2), (in_title, 3), else_=4)
    primary = select(CourseCode.code).where(CourseCode.course_id == Course.course_id,
                                            CourseCode.is_primary.is_(True)).scalar_subquery()

    stmt = select(Course, primary.label("primary")).where(
        or_(code_starts, in_title, in_description))
    if mode == "catalog":
        cutoff = recency_cutoff(today)
        stmt = stmt.where(Course.active.is_(True), or_(
            Course.last_taught_term >= cutoff, Course.source_term >= cutoff,
            Course.source == "manual"))
    if sub is not None:
        stmt = stmt.where(exists().where(CourseCode.course_id == Course.course_id,
                                         CourseCode.subject_short == sub))
    stmt = stmt.order_by(rank, primary, Course.active.desc(), Course.source_term.desc()) \
        .limit(limit)
    return [
        SearchHit(course_id=c.course_id, code=code, title=c.title, credits=credits_text(c),
                  credits_min=float(c.credits_min), credits_max=float(c.credits_max),
                  typically_offered=c.typically_offered, active=c.active,
                  last_taught=format_term(c.last_taught_term) if c.last_taught_term else None)
        for c, code in db.execute(stmt).all()
    ]


def get_course(db: Session, code: str) -> dict[str, Any]:
    """The advisor's `get_course`; inactive courses are found too."""
    normalized = normalize_code(code)
    found = lookup_codes(db, normalized) if normalized else []
    if not found:
        return {"error": "not_found"}
    return course_detail(db, found[0])


def course_detail(db: Session, c: Course) -> dict[str, Any]:
    """The `get_course` fields for one course."""
    codes = codes_of(db, c.course_id)
    out = {
        "code": codes[0], "all_codes": codes, "title": c.title, "credits": credits_text(c),
        "description": c.description,
        "requisites_text": c.requisites_text, "requisites_note": NOT_CHECKED,
        "typically_offered": c.typically_offered, "breadths": c.breadths, "level": c.level,
        "last_taught": format_term(c.last_taught_term) if c.last_taught_term else None,
        "active": c.active,
    }
    if not c.active:
        out["note"] = NOT_CURRENT
    return out


# --- Paste courses (docs/spec.md, API → Paste courses) -------------------------------------------

GRADE_WORDS = frozenset({"A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P"})
MAX_FOUND, MAX_UNKNOWN, MAX_CANDIDATES = 60, 20, 300
_CANDIDATE = re.compile(r"([A-Z&-]+(?: [A-Z&-]+)*) ?(?<!\d)(\d{3})(?!\d)")


@dataclass
class FoundCourse:
    course: Course
    grade: str | None


@dataclass
class FoundCodes:
    courses: list[FoundCourse]
    unknown: list[str]
    truncated: bool


def find_codes(db: Session, text: str) -> FoundCodes:
    """Course codes in pasted text, in order, each with the grade read near it. Saves nothing."""
    cache: dict[str, Course | None] = {}

    def course_for(code: str) -> Course | None:
        if code not in cache:
            cache[code] = next(iter(lookup_codes(db, code)), None)
        return cache[code]

    def unknown_code(words: list[str], number: str) -> str | None:
        for k in range(min(4, len(words)), 0, -1):
            code = normalize_code(f"{' '.join(words[-k:])} {number}")
            if code and split_code(code)[0] in subject_shorts():
                return code
        return normalize_code(f"{words[-1]} {number}")

    found: list[FoundCourse] = []
    unknown: list[str] = []
    seen: set[tuple[str, str]] = set()
    waiting: FoundCourse | None = None  # a course still looking for a grade on a later line
    stopped = False
    for raw in text.splitlines():
        line = " ".join(raw.upper().split())
        on_line: list[FoundCourse] = []
        candidates = 0
        for m in _CANDIDATE.finditer(line):
            candidates += 1
            words, number = m.group(1).split(" "), m.group(2)
            seen.add((m.group(1), number))
            if len(seen) > MAX_CANDIDATES or len(found) > MAX_FOUND:
                stopped = True
                break
            for k in range(min(4, len(words)), 0, -1):
                code = normalize_code(f"{' '.join(words[-k:])} {number}")
                course = course_for(code) if code else None
                if course is not None:
                    on_line.append(FoundCourse(course, None))
                    break
            else:
                code = unknown_code(words, number)
                if code and code not in unknown:
                    unknown.append(code)
        if candidates:
            waiting = None
            if len(on_line) == 1:
                last = line.rsplit(" ", 1)[-1]
                if last in GRADE_WORDS:
                    on_line[0].grade = last
                else:
                    waiting = on_line[0]
            found.extend(on_line)
        elif waiting is not None and line in GRADE_WORDS:
            waiting.grade, waiting = line, None
        if stopped:
            break
    truncated = len(found) > MAX_FOUND or len(unknown) > MAX_UNKNOWN or stopped
    return FoundCodes(found[:MAX_FOUND], unknown[:MAX_UNKNOWN], truncated)
