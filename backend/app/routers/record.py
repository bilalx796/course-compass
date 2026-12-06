"""The student's real record (docs/spec.md, API → Record; Data model → Record entries)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import CurrentUser, require_role
from app.courses import codes_of, find_codes
from app.db import get_session
from app.errors import error_response
from app.models import Course
from app.models import RecordEntry as RecordRow
from app.schemas.student import (
    CreditsEntered,
    ParsedCourse,
    ParseIn,
    ParseOut,
    RecordBatchIn,
    RecordBatchOut,
    RecordIn,
    RecordList,
    RecordOut,
    RecordPatch,
)
from app.student import current_term, get_today
from app.users import utcnow
from catalog.terms import format_term, is_term

router = APIRouter(dependencies=[Depends(require_role("student"))])
Db = Annotated[Session, Depends(get_session)]
Today = Annotated[date, Depends(get_today)]
FIELDS = ("course_id", "term", "status", "grade", "credits", "at_uw")


def out(db: Session, row: RecordRow) -> RecordOut:
    course = db.get(Course, row.course_id)
    return RecordOut(id=row.id, course_id=row.course_id, code=codes_of(db, row.course_id)[0],
                     title=course.title if course else "", term=row.term,
                     term_name=format_term(row.term), status=row.status, grade=row.grade,
                     credits=float(row.credits), at_uw=row.at_uw)


def problems(db: Session, v: dict[str, Any], today: date) -> dict[str, str]:
    """The write rules: a real term not after the current one, grades, credits in range."""
    found: dict[str, str] = {}
    course = db.get(Course, v["course_id"])
    if course is None:
        found["course_id"] = "Not a course in the catalog."
    if not is_term(v["term"]):
        found["term"] = "Not a term code."
    elif v["term"] > current_term(today):
        found["term"] = "That term hasn't started; future courses belong in a plan."
    if v["status"] == "completed" and v["grade"] is None:
        found["grade"] = "A completed course needs a grade."
    elif v["status"] == "in_progress" and v["grade"] is not None:
        found["grade"] = "A course in progress has no grade yet."
    elif v["grade"] == "T" and v["at_uw"]:
        found["at_uw"] = "A T (transfer, AP or exam) credit is not taken at UW–Madison."
    if course is not None and not (
            float(course.credits_min) <= v["credits"] <= float(course.credits_max)):
        found["credits"] = "Credits are outside this course's range."
    return found


def _invalid(fields: dict[str, str]):  # noqa: ANN202
    return error_response(422, "validation_error", "Some fields are not valid.", fields)


def _duplicate():  # noqa: ANN202
    return error_response(409, "conflict", "That course is already on your record for that term.")


def _own(db: Session, user_id: int, entry_id: int) -> RecordRow | None:
    """Another student's entry is 404, so its existence isn't revealed."""
    return db.execute(select(RecordRow).where(RecordRow.id == entry_id,
                                              RecordRow.user_id == user_id)).scalar_one_or_none()


def _clash(db: Session, user_id: int, course_id: str, term: str, except_id: int | None) -> bool:
    stmt = select(RecordRow.id).where(RecordRow.user_id == user_id,
                                      RecordRow.course_id == course_id, RecordRow.term == term)
    return any(i != except_id for i in db.execute(stmt).scalars())


@router.get("/api/record", response_model=RecordList)
def get_record(user: CurrentUser, db: Db) -> RecordList:
    rows = db.execute(select(RecordRow).where(RecordRow.user_id == user.id)
                      .order_by(RecordRow.term, RecordRow.id)).scalars().all()
    totals = {"completed": 0.0, "in_progress": 0.0}
    for r in rows:
        totals[r.status] = round(totals[r.status] + float(r.credits), 2)
    return RecordList(entries=[out(db, r) for r in rows], credits_entered=CreditsEntered(**totals))


@router.post("/api/record", status_code=201, response_model=RecordOut)
def add_entry(body: RecordIn, user: CurrentUser, db: Db, today: Today):
    v = body.model_dump()
    if fields := problems(db, v, today):
        return _invalid(fields)
    if _clash(db, user.id, v["course_id"], v["term"], None):
        return _duplicate()
    now = utcnow()
    row = RecordRow(user_id=user.id, created_at=now, updated_at=now,
                    **{**v, "credits": Decimal(str(v["credits"]))})
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return _duplicate()
    return out(db, row)


@router.post("/api/record/parse", response_model=ParseOut)
def parse_courses(body: ParseIn, user: CurrentUser, db: Db) -> ParseOut:
    """Course codes in pasted text (API → Paste courses). Saves nothing; the text is not kept."""
    found = find_codes(db, body.text)
    mine = set(db.execute(select(RecordRow.course_id)
                          .where(RecordRow.user_id == user.id)).scalars())
    return ParseOut(courses=[ParsedCourse(
        code=codes_of(db, f.course.course_id)[0], course_id=f.course.course_id,
        title=f.course.title, credits_min=float(f.course.credits_min),
        credits_max=float(f.course.credits_max), active=f.course.active, grade=f.grade,
        in_record=f.course.course_id in mine) for f in found.courses],
        unknown=found.unknown, truncated=found.truncated)


def _batch_key(loc: tuple) -> str:
    """Pydantic's ("entries", 3, "grade") → "3.grade"; list-level problems → "entries"."""
    if len(loc) >= 2 and loc[0] == "entries" and isinstance(loc[1], int):
        return ".".join(str(p) for p in loc[1:])
    return "entries" if not loc or loc[0] == "entries" else ".".join(str(p) for p in loc)


@router.post("/api/record/batch", status_code=201, response_model=RecordBatchOut)
def add_entries(user: CurrentUser, db: Db, today: Today, payload: Any = Body(None)):  # noqa: B008
    """Several entries, all or nothing (API → Paste courses). The body is `RecordBatchIn`, checked
    here rather than by FastAPI so that its errors are keyed by entry ("3.grade")."""
    try:
        body = RecordBatchIn.model_validate(payload)
    except ValidationError as e:
        fields: dict[str, str] = {}
        for err in e.errors():
            fields.setdefault(_batch_key(tuple(err.get("loc", ()))), str(err.get("msg")))
        return _invalid(fields)
    entries = [entry.model_dump() for entry in body.entries]
    fields = {}
    taken: set[tuple[str, str]] = set()
    for i, v in enumerate(entries):
        if found := problems(db, v, today):
            fields |= {f"{i}.{k}": msg for k, msg in found.items()}
        elif (v["course_id"], v["term"]) in taken or _clash(db, user.id, v["course_id"],
                                                            v["term"], None):
            fields[f"{i}.term"] = "Already on your record for this term."
        taken.add((v["course_id"], v["term"]))
    if fields:
        return _invalid(fields)
    now = utcnow()
    rows = [RecordRow(user_id=user.id, created_at=now, updated_at=now,
                      **{**v, "credits": Decimal(str(v["credits"]))}) for v in entries]
    db.add_all(rows)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return _duplicate()
    return RecordBatchOut(entries=[out(db, r) for r in rows])


@router.patch("/api/record/{entry_id}", response_model=RecordOut)
def edit_entry(entry_id: int, body: RecordPatch, user: CurrentUser, db: Db, today: Today):
    row = _own(db, user.id, entry_id)
    if row is None:
        return error_response(404, "not_found", "Not found.")
    v = {k: getattr(row, k) for k in FIELDS}
    v["credits"] = float(v["credits"])
    v.update(body.model_dump(exclude_unset=True))
    if fields := problems(db, v, today):
        return _invalid(fields)
    if _clash(db, user.id, v["course_id"], v["term"], row.id):
        return _duplicate()
    for k in FIELDS:
        setattr(row, k, Decimal(str(v[k])) if k == "credits" else v[k])
    row.updated_at = utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return _duplicate()
    return out(db, row)


@router.delete("/api/record/{entry_id}", status_code=204, response_class=Response)
def delete_entry(entry_id: int, user: CurrentUser, db: Db) -> Response:
    row = _own(db, user.id, entry_id)
    if row is None:
        return error_response(404, "not_found", "Not found.")
    db.delete(row)
    db.commit()
    return Response(status_code=204)
