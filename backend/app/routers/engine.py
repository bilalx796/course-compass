"""Audit, discovery and prerequisite endpoints (docs/spec.md, API → Engine).

The engine's `model_dump_json()` is returned byte for byte; the screens show nothing that is not in
it.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app import student
from app.auth import CurrentUser, require_role
from app.db import get_session
from app.errors import error_response
from app.models import Course
from app.rules_store import published_programs
from app.schemas.responses import ok
from app.schemas.student import ProgramSummary
from audit_engine.models import Discovery, PrereqResult, ProgramAudit
from catalog.terms import is_term

router = APIRouter(dependencies=[Depends(require_role("student"))])
Db = Annotated[Session, Depends(get_session)]


def engine_json(model) -> Response:  # noqa: ANN001
    return Response(content=model.model_dump_json(), media_type="application/json")


@router.get("/api/programs", response_model=list[ProgramSummary])
def programs(db: Db) -> list[ProgramSummary]:
    return [ProgramSummary(slug=p.slug, name=p.name, type=p.type, catalog_year=p.catalog_year,
                           declared_name=p.declared_name, source_url=p.source_url)
            for p in (r.document.program for r in published_programs(db))]


@router.get("/api/audit/{slug}", response_class=Response, responses=ok(ProgramAudit))
def audit(slug: str, user: CurrentUser, db: Db) -> Response:
    result = student.audit(db, user, slug)
    if result is None:
        return error_response(404, "not_found", "Not found.")
    return engine_json(result)


@router.get("/api/discovery", response_class=Response, responses=ok(Discovery))
def discovery(user: CurrentUser, db: Db,
              view: Annotated[Literal["close", "related"], Query()] = "close") -> Response:
    return engine_json(student.discovery(db, user, related=view == "related"))


@router.get("/api/prereqs", response_class=Response, responses=ok(PrereqResult))
def prereqs(user: CurrentUser, db: Db,
            course_id: Annotated[str, Query(min_length=1, max_length=40)],
            term: Annotated[str, Query(min_length=1, max_length=8)]) -> Response:
    if not is_term(term):
        return error_response(422, "validation_error", "Some fields are not valid.",
                              {"term": "Not a term code."})
    if db.get(Course, course_id) is None:
        return error_response(404, "not_found", "Not found.")
    return engine_json(student.prereqs(db, user, course_id, term))
