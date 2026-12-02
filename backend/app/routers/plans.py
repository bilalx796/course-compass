"""Plans, projection and would-count (docs/spec.md, API → Plans; Data model → Plans; API →
Projection and would-count-toward). The real record never changes here."""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import student
from app.auth import CurrentUser, require_role
from app.courses import codes_of
from app.db import get_session
from app.errors import error_response
from app.models import AdvisorRun, Course, Plan, PlanEntry
from app.schemas.responses import Projection, WouldCount, ok
from app.schemas.student import (
    PlanEntryIn,
    PlanEntryOut,
    PlanIn,
    PlanOut,
    PlanSummary,
    ProjectIn,
    WouldCountIn,
)
from app.student import PlannedCourse, current_term, get_today
from app.users import utcnow

router = APIRouter(dependencies=[Depends(require_role("student"))])
Db = Annotated[Session, Depends(get_session)]
Today = Annotated[date, Depends(get_today)]
MAX_PLANS = 5


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _planned(entries: list[PlanEntryIn]) -> list[PlannedCourse]:
    return [PlannedCourse(course_id=e.course_id, term=e.term, credits=e.credits) for e in entries]


def _invalid(fields: dict[str, str]) -> JSONResponse:
    return error_response(422, "validation_error", "Some fields are not valid.", fields)


def _engine(model: Any) -> Any:
    """An engine output as plain JSON values, unchanged."""
    return json.loads(model.model_dump_json())


def _own(db: Session, user_id: int, plan_id: int) -> Plan | None:
    """Another student's plan is 404, so its existence isn't revealed."""
    return db.execute(select(Plan).where(Plan.id == plan_id, Plan.user_id == user_id)
                      ).scalar_one_or_none()


def _entries(db: Session, plan_id: int) -> list[PlanEntry]:
    return list(db.execute(select(PlanEntry).where(PlanEntry.plan_id == plan_id)
                           .order_by(PlanEntry.term, PlanEntry.id)).scalars())


def _out(db: Session, plan: Plan, today: date) -> PlanOut:
    now = current_term(today)
    entries = []
    for e in _entries(db, plan.id):
        course = db.get(Course, e.course_id)
        entries.append(PlanEntryOut(course_id=e.course_id, code=codes_of(db, e.course_id)[0],
                                    title=course.title if course else "", term=e.term,
                                    credits=float(e.credits), started=e.term <= now))
    return PlanOut(id=plan.id, name=plan.name, programs=list(plan.programs),
                   from_advisor_run_id=plan.from_advisor_run_id, created_at=_iso(plan.created_at),
                   updated_at=_iso(plan.updated_at), entries=entries)


def _check(db: Session, user_id: int, body: PlanIn, today: date,
           plan_id: int | None) -> JSONResponse | None:
    fields = student.plan_problems(db, user_id, body.programs, _planned(body.entries), today,
                                   allow_started=False)
    if body.from_advisor_run_id is not None:
        run = db.get(AdvisorRun, body.from_advisor_run_id)
        if run is None or run.user_id != user_id or run.status != "answered":
            fields["from_advisor_run_id"] = "Not one of your answered advisor runs."
    if fields:
        return _invalid(fields)
    taken = db.execute(select(Plan.id).where(Plan.user_id == user_id, Plan.name == body.name)
                       ).scalars().all()
    if any(i != plan_id for i in taken):
        return error_response(409, "conflict", "You already have a plan with that name.")
    if plan_id is None:
        count = db.execute(select(func.count()).select_from(Plan)
                           .where(Plan.user_id == user_id)).scalar_one()
        if count >= MAX_PLANS:
            return error_response(409, "conflict", "You already have 5 plans; delete one first.")
    return None


def _write_entries(db: Session, plan: Plan, entries: list[PlanEntryIn]) -> None:
    db.query(PlanEntry).filter(PlanEntry.plan_id == plan.id).delete()
    db.add_all(PlanEntry(plan_id=plan.id, course_id=e.course_id, term=e.term,
                         credits=Decimal(str(e.credits))) for e in entries)


@router.get("/api/plans", response_model=list[PlanSummary])
def list_plans(user: CurrentUser, db: Db) -> list[PlanSummary]:
    plans = db.execute(select(Plan).where(Plan.user_id == user.id).order_by(Plan.id)).scalars()
    out = []
    for p in plans:
        entries = _entries(db, p.id)
        out.append(PlanSummary(id=p.id, name=p.name, programs=list(p.programs),
                               from_advisor_run_id=p.from_advisor_run_id,
                               updated_at=_iso(p.updated_at),
                               term_count=len({e.term for e in entries}),
                               course_count=len(entries)))
    return out


@router.post("/api/plans", status_code=201, response_model=PlanOut)
def create_plan(body: PlanIn, user: CurrentUser, db: Db, today: Today):
    if refused := _check(db, user.id, body, today, None):
        return refused
    now = utcnow()
    plan = Plan(user_id=user.id, name=body.name, programs=list(body.programs),
                from_advisor_run_id=body.from_advisor_run_id, created_at=now, updated_at=now)
    db.add(plan)
    try:
        db.flush()
        _write_entries(db, plan, body.entries)
        db.commit()
    except IntegrityError:
        db.rollback()
        return error_response(409, "conflict", "You already have a plan with that name.")
    return _out(db, plan, today)


@router.post("/api/plans/project", response_model=None, responses=ok(Projection))
def project(body: ProjectIn, user: CurrentUser, db: Db, today: Today):
    entries = _planned(body.entries)
    fields = student.plan_problems(db, user.id, body.programs, entries, today,
                                   allow_started=True)
    if fields:
        return _invalid(fields)
    result = student.project(db, user, body.programs, entries, today)
    return JSONResponse({
        "audits": [_engine(a) for a in result["audits"]],
        "prereqs": [{**p, "result": _engine(p["result"])} for p in result["prereqs"]],
        "credits_by_term": result["credits_by_term"],
        "started_terms": result["started_terms"],
    })


@router.post("/api/plans/would-count", response_model=None, responses=ok(WouldCount))
def would_count(body: WouldCountIn, user: CurrentUser, db: Db, today: Today):
    entries = _planned(body.entries)
    # Only the plan's own problems refuse the request; each candidate is checked on its own.
    fields = student.plan_problems(db, user.id, body.programs, entries, today, allow_started=True)
    if fields:
        return _invalid(fields)
    candidates = []
    for c in body.candidates:
        course = db.get(Course, c.course_id)
        credits = float(course.credits_min) if course and course.credits_min > 0 else 1.0
        candidates.append(PlannedCourse(course_id=c.course_id, term=c.term, credits=credits))
    result = student.would_count(db, user, body.programs, entries, candidates, today)
    return JSONResponse({"results": [
        {**r, "prereq": None if r["prereq"] is None else _engine(r["prereq"])}
        for r in result["results"]]})


@router.get("/api/plans/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: int, user: CurrentUser, db: Db, today: Today):
    plan = _own(db, user.id, plan_id)
    if plan is None:
        return error_response(404, "not_found", "Not found.")
    return _out(db, plan, today)


@router.put("/api/plans/{plan_id}", response_model=PlanOut)
def replace_plan(plan_id: int, body: PlanIn, user: CurrentUser, db: Db, today: Today):
    plan = _own(db, user.id, plan_id)
    if plan is None:
        return error_response(404, "not_found", "Not found.")
    if refused := _check(db, user.id, body, today, plan_id):
        return refused
    plan.name, plan.programs = body.name, list(body.programs)
    plan.from_advisor_run_id, plan.updated_at = body.from_advisor_run_id, utcnow()
    try:
        _write_entries(db, plan, body.entries)
        db.commit()
    except IntegrityError:
        db.rollback()
        return error_response(409, "conflict", "You already have a plan with that name.")
    return _out(db, plan, today)


@router.delete("/api/plans/{plan_id}", status_code=204, response_class=Response)
def delete_plan(plan_id: int, user: CurrentUser, db: Db) -> Response:
    plan = _own(db, user.id, plan_id)
    if plan is None:
        return error_response(404, "not_found", "Not found.")
    db.delete(plan)
    db.commit()
    return Response(status_code=204)
