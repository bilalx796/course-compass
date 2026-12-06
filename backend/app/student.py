"""A student's record, audits and plan projections, as plain functions.

The record, engine and plan routes call these, and the advisor's tools will too (docs/spec.md,
AI pipeline → Advisor tool list): every function takes the `user_id` as a required argument, and
the caller passes the session's user. The engine decides every status; this module only gathers
its inputs and passes its output on unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.courses import codes_of
from app.models import Course, User
from app.models import RecordEntry as RecordRow
from app.rules_store import published_prereq, published_program, published_programs
from audit_engine import audit_program, check_prereqs, discover
from audit_engine.models import (
    CourseFacts,
    Discovery,
    PrereqResult,
    ProgramAudit,
    PublishedRules,
    RecordEntry,
)
from catalog.terms import make_term

MAX_PLAN_PROGRAMS = 3
# Grades that don't count toward requirements, or are still unknown (docs/spec.md, Grades).
CAN_PLAN_AGAIN = frozenset({"F", "U", "N", "W", "I", "NR"})


def get_today() -> date:
    """FastAPI dependency for today's date, so tests can fix it."""
    return date.today()


def current_term(today: date) -> str:
    """Spring (Jan 1 – May 31), Summer (Jun 1 – Aug 31), Fall (Sep 1 – Dec 31) of today's year
    (docs/spec.md, AI pipeline → Advisor flow)."""
    if today.month <= 5:
        return make_term("Spring", today.year)
    if today.month <= 8:
        return make_term("Summer", today.year)
    return make_term("Fall", today.year)


# --- inputs for the engine ------------------------------------------------------------------


@dataclass(frozen=True)
class PlannedCourse:
    course_id: str
    term: str
    credits: float


def record_rows(db: Session, user_id: int) -> list[RecordRow]:
    return list(db.execute(select(RecordRow).where(RecordRow.user_id == user_id)
                           .order_by(RecordRow.term, RecordRow.id)).scalars())


def to_entry(row: RecordRow) -> RecordEntry:
    return RecordEntry(course_id=row.course_id, term=row.term, status=row.status,
                       grade=row.grade, credits=float(row.credits), at_uw=row.at_uw)


def engine_record(db: Session, user_id: int,
                  planned: Iterable[PlannedCourse] = ()) -> list[RecordEntry]:
    """The student's real record, plus plan entries as `planned` (grade null, at_uw true)."""
    out = [to_entry(r) for r in record_rows(db, user_id)]
    out += [RecordEntry(course_id=p.course_id, term=p.term, status="planned", grade=None,
                        credits=p.credits, at_uw=True) for p in planned]
    return out


def facts(db: Session, course_ids: Iterable[str]) -> dict[str, CourseFacts]:
    """CourseFacts for these courses: all codes, primary first, inactive courses included."""
    out: dict[str, CourseFacts] = {}
    for cid in sorted(set(course_ids)):
        c = db.get(Course, cid)
        if c is None:
            continue
        out[cid] = CourseFacts(course_id=cid, codes=codes_of(db, cid), repeatable=c.repeatable,
                               credits_min=float(c.credits_min),
                               credits_max=float(c.credits_max),
                               has_requisites=bool((c.requisites_text or "").strip()))
    return out


def declared_slugs(db: Session, user: User) -> list[str]:
    """Slugs of the published programs whose declared_name the student has declared."""
    declared = set(user.declared_programs or [])
    return sorted(r.document.program.slug for r in published_programs(db)
                  if r.document.program.declared_name in declared)


# --- audits ---------------------------------------------------------------------------------


def audit(db: Session, user: User, slug: str,
          planned: Iterable[PlannedCourse] = ()) -> ProgramAudit | None:
    rules = published_program(db, slug)
    if rules is None:
        return None
    record = engine_record(db, user.id, planned)
    return audit_program(rules, record, facts(db, [e.course_id for e in record]),
                         list(user.declared_programs or []))


def discovery(db: Session, user: User, related: bool = False) -> Discovery:
    record = engine_record(db, user.id)
    return discover(published_programs(db), record, facts(db, [e.course_id for e in record]),
                    list(user.declared_programs or []), related=related)


def prereqs(db: Session, user: User, course_id: str, term: str,
            planned: Iterable[PlannedCourse] = ()) -> PrereqResult:
    record = engine_record(db, user.id, planned)
    catalog = facts(db, [course_id, *(e.course_id for e in record)])
    rules: PublishedRules | None = published_prereq(db, course_id)
    return check_prereqs(rules, course_id, term, record, catalog)


# --- plans ----------------------------------------------------------------------------------


def codes_not_plannable_again(db: Session, user_id: int) -> set[str]:
    """Every code of the courses passed or in progress on the record. A non-repeatable course with
    one of them can't be planned; one with only failed or unknown attempts can (docs/spec.md, Data
    model → Plans)."""
    return {code for r in record_rows(db, user_id)
            if r.status != "completed" or r.grade not in CAN_PLAN_AGAIN
            for code in codes_of(db, r.course_id)}


def plan_problems(db: Session, user_id: int, programs: list[str],
                  entries: list[PlannedCourse], today: date, *,
                  allow_started: bool) -> dict[str, str]:
    """The plan save rules (docs/spec.md, Data model → Plans). Returns field → message; empty if
    the plan may be saved. `allow_started` is for projection, which accepts started terms."""
    from catalog.terms import is_term

    problems: dict[str, str] = {}
    published = {r.document.program.slug for r in published_programs(db)}
    if len(programs) > MAX_PLAN_PROGRAMS or len(set(programs)) != len(programs):
        problems["programs"] = "Choose at most 3 different programs."
    elif any(p not in published for p in programs):
        problems["programs"] = "Not a published program."

    now = current_term(today)
    terms = sorted({e.term for e in entries})
    if len(terms) > 10:
        problems["entries"] = "A plan holds at most 10 terms."
    seen: set[tuple[str, str]] = set()
    record_codes = codes_not_plannable_again(db, user_id)
    for i, e in enumerate(entries):
        at = f"entries[{i}]"
        if (e.course_id, e.term) in seen:
            problems[at] = "This course is already in that term."
            continue
        seen.add((e.course_id, e.term))
        if not is_term(e.term):
            problems[f"{at}.term"] = "Not a term code."
            continue
        if not allow_started and e.term <= now:
            problems[f"{at}.term"] = "This term has started; plans are for future terms."
        course = db.get(Course, e.course_id)
        if course is None or not course.active:
            problems[f"{at}.course_id"] = "Not a course in the current catalog."
            continue
        if not float(course.credits_min) <= e.credits <= float(course.credits_max):
            problems[f"{at}.credits"] = (f"Credits must be between {_num(course.credits_min)} "
                                         f"and {_num(course.credits_max)}.")
        if not course.repeatable and set(codes_of(db, course.course_id)) & record_codes:
            problems[f"{at}.course_id"] = "Already on your record."
    for term in terms:
        if sum(1 for e in entries if e.term == term) > 10:
            problems["entries"] = f"At most 10 courses in term {term}."
    return problems


def _num(x: Decimal | float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{float(x):g}"


def projected_slugs(db: Session, user: User, programs: list[str]) -> list[str]:
    return sorted(set(programs) | set(declared_slugs(db, user)))


def project(db: Session, user: User, programs: list[str], entries: list[PlannedCourse],
            today: date) -> dict[str, Any]:
    """The planner's projection (docs/spec.md, API → Projection and would-count-toward). Nothing
    is written. Engine outputs are embedded unchanged."""
    audits = [audit(db, user, slug, entries) for slug in projected_slugs(db, user, programs)]
    credits_by_term: dict[str, float] = {}
    for e in entries:
        credits_by_term[e.term] = round(credits_by_term.get(e.term, 0.0) + e.credits, 2)
    now = current_term(today)
    return {
        "audits": [a for a in audits if a is not None],
        "prereqs": [{"course_id": e.course_id, "term": e.term,
                     "result": prereqs(db, user, e.course_id, e.term, entries)}
                    for e in entries],
        "credits_by_term": dict(sorted(credits_by_term.items())),
        "started_terms": sorted({e.term for e in entries if e.term <= now}),
    }


def _assigned(audit_: ProgramAudit) -> dict[str, set[str]]:
    return {n.id: {a.course_id for a in n.assigned} for n in audit_.requirements}


def candidate_problem(db: Session, user_id: int, programs: list[str],
                      entries: list[PlannedCourse], cand: PlannedCourse,
                      today: date) -> str | None:
    """The first plan save rule that the plan plus this one candidate breaks, or None. The plan
    itself must already pass, so any problem found is the candidate's."""
    fields = plan_problems(db, user_id, programs, [*entries, cand], today, allow_started=True)
    return next(iter(fields.values()), None)


def would_count(db: Session, user: User, programs: list[str], entries: list[PlannedCourse],
                candidates: list[PlannedCourse], today: date) -> dict[str, Any]:
    """Checks each candidate on its own against the plan (docs/spec.md, API → Projection and
    would-count-toward); one that fails gets `problem` and is not projected. Projects the plan once
    without the candidates, then once per remaining candidate with it added. A candidate counts
    toward a requirement when its course_id is in that requirement's `assigned` with the candidate
    but was not before. The plan itself must already pass the save rules."""
    slugs = projected_slugs(db, user, programs)
    base = {s: a for s in slugs if (a := audit(db, user, s, entries)) is not None}
    results: list[dict[str, Any]] = []
    for cand in candidates:
        if problem := candidate_problem(db, user.id, programs, entries, cand, today):
            results.append({"course_id": cand.course_id, "problem": problem,
                            "counts_toward": [], "prereq": None})
            continue
        counts = []
        for slug, before in base.items():
            after = audit(db, user, slug, [*entries, cand])
            assert after is not None
            old, labels = _assigned(before), {n.id: n.label for n in after.requirements}
            for node_id, courses in _assigned(after).items():
                if cand.course_id in courses and cand.course_id not in old.get(node_id, set()):
                    counts.append({"slug": slug, "requirement_id": node_id,
                                   "label": labels[node_id]})
        results.append({"course_id": cand.course_id, "problem": None, "counts_toward": counts,
                        "prereq": prereqs(db, user, cand.course_id, cand.term,
                                          [*entries, cand])})
    return {"results": results}
