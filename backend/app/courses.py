"""Course lookups for the API and the advisor tools (docs/spec.md, Course data import → How the
rest of the app uses course data). Matching happens in SQL; the collation makes it
case-insensitive. No UW access."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from sqlalchemy import Select, case, exists, or_, select
from sqlalchemy.orm import Session

from app.models import Course, CourseCode
from catalog.codes import normalize_code, normalize_query, subject_shorts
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

