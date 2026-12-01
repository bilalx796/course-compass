"""Course search and detail (docs/spec.md, API → Courses; Course data import → Advisor tools)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import require_role
from app.courses import InvalidArgument, course_detail, search_courses
from app.db import get_session
from app.errors import error_response
from app.models import Course
from app.schemas.responses import CourseDetail, CourseHit, ok
from app.student import get_today

router = APIRouter(dependencies=[Depends(require_role("student", "admin"))])
Db = Annotated[Session, Depends(get_session)]
Today = Annotated[date, Depends(get_today)]


@router.get("/api/courses/search", response_model=None,
            responses=ok(list[CourseHit]))
def search(db: Db, today: Today,
           q: Annotated[str, Query(max_length=200)],
           mode: Literal["catalog", "picker"],
           subject: Annotated[str | None, Query(max_length=40)] = None,
           limit: Annotated[int, Query(ge=1, le=20)] = 10) -> Any:
    query = q.strip()
    if not 1 <= len(query) <= 100:
        return error_response(422, "validation_error", "Some fields are not valid.",
                              {"q": "Use 1–100 characters."})
    try:
        hits = search_courses(db, query, subject or None, limit, today=today, mode=mode)
    except InvalidArgument:  # the only remaining cause is an unknown subject
        return error_response(422, "validation_error", "Some fields are not valid.",
                              {"subject": "Not an imported subject."})
    return [asdict(h) for h in hits]


@router.get("/api/courses/{course_id}", response_model=None,
            responses=ok(CourseDetail))
def detail(course_id: str, db: Db) -> Any:
    course = db.get(Course, course_id) if len(course_id) <= 40 else None
    if course is None:
        return error_response(404, "not_found", "Not found.")
    return {**course_detail(db, course), "course_id": course.course_id,
            "credits_min": float(course.credits_min), "credits_max": float(course.credits_max)}
