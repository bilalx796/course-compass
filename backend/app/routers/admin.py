"""Admin endpoints: rule versions and AI imports (docs/spec.md, API → Admin; AI pipeline → Import
flow, Review screen). Admin only, declared at router level."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules_store, student
from app.ai import importer
from app.ai.guards import find_instruction_lines
from app.auth import CurrentUser, require_role
from app.courses import codes_of
from app.db import get_engine, get_session
from app.errors import error_response
from app.models import Course, RuleImport, RuleVersion, User
from app.schemas.admin import ApproveIn, BatchIn, DraftEdit, DraftIn, ImportIn
from app.schemas.responses import (
    AdminProgram,
    BatchStarted,
    ExportFile,
    ImportRow,
    ImportStarted,
    VersionDetail,
    VersionSummary,
    ok,
)
from audit_engine import audit_program
from audit_engine.models import CourseFacts, PublishedRules, RecordEntry
from audit_engine.validate import TEST_TERM, named_codes, normalize_quote

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_role("admin"))])
Db = Annotated[Session, Depends(get_session)]

# The six programs in docs/spec.md, Program rules → Scope (build order).
SCOPE = [
    ("cs-bs", "Computer Sciences, BS", "major"),
    ("stat-cert", "Statistics certificate", "certificate"),
    ("ds-cert", "Data Science certificate", "certificate"),
    ("math-cert", "Mathematics certificate", "certificate"),
    ("math-bs", "Mathematics, BS", "major"),
    ("stat-bs", "Statistics, BS", "major"),
]


def _refused(exc: rules_store.StoreError | importer.ImportRefused) -> JSONResponse:
    fields = None
    if isinstance(exc, rules_store.StoreError) and exc.errors:
        fields = {e["where"] or "document": e["message"] for e in exc.errors}
    return error_response(exc.status, exc.code, exc.message, fields)


def _summary(row: RuleVersion) -> dict:
    return {"id": row.id, "kind": row.kind, "program_slug": row.program_slug,
            "course_id": row.course_id, "version": row.version, "status": row.status,
            "created_at": row.created_at.isoformat(), "created_by": row.created_by,
            "approved_by": row.approved_by,
            "approved_at": row.approved_at.isoformat() if row.approved_at else None,
            "created_from_import_id": row.created_from_import_id}


def _import_row(row: RuleImport) -> dict:
    return {"id": row.id, "kind": row.kind, "program_slug": row.program_slug,
            "course_id": row.course_id, "program_form": row.program_form,
            "batch_id": row.batch_id, "status": row.status, "model_id": row.model_id,
            "prompt_version": row.prompt_version, "raw_outputs": row.raw_outputs,
            "instruction_flags": row.instruction_flags, "error": row.error,
            "draft_version_id": row.draft_version_id, "input_tokens": row.input_tokens,
            "output_tokens": row.output_tokens, "latency_ms": row.latency_ms,
            "created_at": row.created_at.isoformat(),
            "finished_at": row.finished_at.isoformat() if row.finished_at else None}


def _test_audit(document: Any) -> dict | None:
    """Validation step 8's two audits, shown to the admin (display only)."""
    try:
        rules = PublishedRules(document=document, version=1)
    except Exception:
        return None
    if rules.document.kind != "program":
        return None
    codes = named_codes(rules.document)  # type: ignore[arg-type]
    catalog = {f"test:{c}": CourseFacts(course_id=f"test:{c}", codes=[c], repeatable=False,
                                        credits_min=3, credits_max=3, has_requisites=False)
               for c in codes}
    record = [RecordEntry(course_id=cid, term=TEST_TERM, status="completed", grade="A",
                          credits=3, at_uw=True) for cid in catalog]
    out = {}
    for name, rec, cat in (("empty_record", [], {}), ("every_named_course", record, catalog)):
        try:
            a = audit_program(rules, rec, cat, [])
            out[name] = {"status": a.status, "x_of_y": a.x_of_y.model_dump()}
        except Exception as exc:  # shown, never raised
            out[name] = {"error": str(exc)}
    return out


def _demo_audits(db: Session, document: Any) -> list[dict]:
    """Each **demo** student's status and X/Y under this draft (display only). Never a real
    student: only `is_demo` accounts."""
    try:
        rules = PublishedRules(document=document, version=1)
    except Exception:
        return []
    if rules.document.kind != "program":
        return []
    out = []
    demos = db.scalars(select(User).where(User.is_demo.is_(True)).order_by(User.username))
    for user in demos:
        try:
            record = student.engine_record(db, user.id)
            a = audit_program(rules, record, student.facts(db, [e.course_id for e in record]),
                              list(user.declared_programs or []))
            out.append({"username": user.username, "status": a.status,
                        "x_of_y": a.x_of_y.model_dump()})
        except Exception as exc:  # shown, never raised
            out.append({"username": user.username, "error": str(exc)})
    return out


# Every list whose items carry an `id` and a `source_quote` (program and prerequisite documents).
_QUOTED_LISTS = ("course_sets", "requirements", "to_declare", "constraints", "notes", "nodes")


def highlights(document: Any, source_text: str) -> dict:
    """What the review page highlights (docs/spec.md, Frontend structure → Step 7b): the normalized
    source text, the instruction-like sentences and every occurrence of each item's quote, all as
    offsets into that text. The document is walked as plain JSON, so a draft with shape errors
    still gets highlights; a quote that isn't found gets no span (Validation reports it)."""
    source = normalize_quote(source_text)
    flags = [{"start": f.start, "end": f.end} for f in find_instruction_lines(source_text)]
    quotes = []
    for name in _QUOTED_LISTS:
        items = document.get(name) if isinstance(document, dict) else None
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            quote = normalize_quote(str(item.get("source_quote") or ""))
            if not quote:
                continue
            start = source.find(quote)
            while start != -1:
                end = start + len(quote)
                quotes.append({"id": str(item.get("id")), "start": start, "end": end})
                start = source.find(quote, start + 1)
    return {"source": source, "flags": flags, "quotes": quotes}


# --- programs and rule versions -------------------------------------------------------------


@router.get("/programs", response_model=None, responses=ok(list[AdminProgram]))
def list_programs(db: Db) -> list[dict]:
    rows = db.execute(select(RuleVersion).where(RuleVersion.kind == "program")
                      .order_by(RuleVersion.version)).scalars().all()
    known = {slug: (name, kind) for slug, name, kind in SCOPE}
    for r in rows:
        if r.program_slug not in known:
            p = (r.document or {}).get("program") or {} if isinstance(r.document, dict) else {}
            known[r.program_slug] = (p.get("name", r.program_slug), p.get("type"))
    out = []
    for slug, (name, kind) in known.items():
        mine = [r for r in rows if r.program_slug == slug]
        published = next((r.version for r in mine if r.status == "published"), None)
        drafts = [{"id": r.id, "version": r.version, "created_at": r.created_at.isoformat(),
                   "error_count": len(rules_store.review(db, r.document, r.source_text).errors)}
                  for r in mine if r.status == "draft"]
        out.append({"slug": slug, "name": name, "type": kind, "published_version": published,
                    "drafts": drafts})
    return out


@router.get("/rule-versions", response_model=None,
            responses=ok(list[VersionSummary]))
def list_versions(db: Db, kind: str | None = None, program_slug: str | None = None,
                  course_id: str | None = None, status: str | None = None) -> list[dict]:
    stmt = select(RuleVersion).order_by(RuleVersion.id)
    for col, value in ((RuleVersion.kind, kind), (RuleVersion.program_slug, program_slug),
                       (RuleVersion.course_id, course_id), (RuleVersion.status, status)):
        if value is not None:
            stmt = stmt.where(col == value)
    return [_summary(r) for r in db.execute(stmt).scalars()]


@router.get("/rule-versions/{version_id}", response_model=None, responses=ok(VersionDetail))
def get_version(version_id: int, db: Db) -> dict | JSONResponse:
    row = db.get(RuleVersion, version_id)
    if row is None:
        return error_response(404, "not_found", "Not found.")
    r = rules_store.review(db, row.document, row.source_text)
    imp = db.get(RuleImport, row.created_from_import_id) if row.created_from_import_id else None
    return {
        "row": _summary(row), "document": row.document, "source_text": row.source_text,
        "validation": {"errors": [e.model_dump() for e in r.errors], "unsure": r.unsure,
                       "warnings": r.warnings},
        "test_audit": _test_audit(row.document),
        "demo_audits": _demo_audits(db, row.document),
        "import": _import_row(imp) if imp else None,
        "highlights": highlights(row.document, row.source_text),
    }


def _empty_document(kind: str, form: dict | None, course_code: str | None) -> dict:
    if kind == "program":
        return {"schema_version": 1, "kind": "program", "program": form,
                "eligibility": {"not_with": []}, "letter_grades_only": False,
                "max_shared_credits": None, "count_repeats_once": [], "course_sets": [],
                "requirements": [], "to_declare": [], "constraints": [], "notes": []}
    return {"schema_version": 1, "kind": "prereq", "course": course_code, "nodes": []}


@router.post("/rule-versions", status_code=201, response_model=None,
             responses=ok(VersionSummary, 201))
def create_version(body: DraftIn, user: CurrentUser, db: Db) -> dict | JSONResponse:
    """A hand-written draft, empty or copied from another version."""
    try:
        if body.kind == "program":
            form = importer.check_program_form(body.program_form or {})
            owner = {"program_slug": form["slug"]}
            code = None
        else:
            course = db.get(Course, body.course_id) if body.course_id else None
            if course is None:
                return error_response(404, "not_found", "Not found.")
            form, owner = None, {"course_id": course.course_id}
            code = codes_of(db, course.course_id)[0]
        document = _empty_document(body.kind, form, code)
        if body.from_version_id is not None:
            source = db.get(RuleVersion, body.from_version_id)
            if source is None or source.kind != body.kind:
                return error_response(404, "not_found", "Not found.")
            document = source.document
        row = rules_store.create_draft(db, kind=body.kind, document=document,
                                       source_text=body.source_text, created_by=user.id,
                                       **owner)
    except (rules_store.StoreError, importer.ImportRefused) as exc:
        return _refused(exc)
    return _summary(row)


@router.put("/rule-versions/{version_id}", response_model=None,
            responses=ok(VersionSummary))
def edit_version(version_id: int, body: DraftEdit, db: Db) -> dict | JSONResponse:
    try:
        row = rules_store.edit_draft(db, version_id, body.document, body.source_text)
    except rules_store.StoreError as exc:
        return _refused(exc)
    return _summary(row)


@router.post("/rule-versions/{version_id}/approve", response_model=None,
             responses=ok(VersionSummary))
def approve_version(version_id: int, body: ApproveIn, user: CurrentUser,
                    db: Db) -> dict | JSONResponse:
    try:
        row = rules_store.approve(db, version_id, approved_by=user.id,
                                  acknowledged_warnings=body.acknowledged_warnings)
    except rules_store.StoreError as exc:
        db.rollback()
        return _refused(exc)
    return _summary(row)


@router.post("/rule-versions/{version_id}/discard", response_model=None,
             responses=ok(VersionSummary))
def discard_version(version_id: int, db: Db) -> dict | JSONResponse:
    try:
        return _summary(rules_store.discard_draft(db, version_id))
    except rules_store.StoreError as exc:
        return _refused(exc)


@router.get("/rule-versions/{version_id}/export", response_model=None,
            responses=ok(ExportFile))
def export_version(version_id: int, db: Db) -> Response:
    row = db.get(RuleVersion, version_id)
    if row is None:
        return error_response(404, "not_found", "Not found.")
    try:
        body = rules_store.export_file(row)
    except rules_store.StoreError as exc:
        return _refused(exc)
    name = rules_store.export_name(db, row).rsplit("/", 1)[-1]
    return Response(json.dumps(body, indent=2, ensure_ascii=False) + "\n",
                    media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- imports --------------------------------------------------------------------------------


def _run_jobs(app_state: Any, import_ids: list[int]) -> None:
    """The background job: its own database session, the app's model client."""
    with Session(get_engine()) as db:
        client = app_state.model_client()
        if len(import_ids) == 1:
            importer.run_safely(db, import_ids[0], client)
        else:
            importer.run_batch(db, import_ids, client)


@router.post("/imports", status_code=202, response_model=None,
             responses=ok(ImportStarted, 202))
def start_import(body: ImportIn, request: Request, tasks: BackgroundTasks, user: CurrentUser,
                 db: Db) -> dict | JSONResponse:
    try:
        if body.kind == "program":
            import_id = importer.start_program_import(
                db, created_by=user.id, program_form=body.program_form or {},
                source_text=body.source_text or "")
        else:
            import_id = importer.start_prereq_import(db, created_by=user.id,
                                                     course_id=body.course_id or "")
    except importer.ImportRefused as exc:
        return _refused(exc)
    tasks.add_task(_run_jobs, request.app.state, [import_id])
    return {"id": import_id}


@router.post("/imports/prereq-batch", status_code=202, response_model=None,
             responses=ok(BatchStarted, 202))
def start_batch(body: BatchIn, request: Request, tasks: BackgroundTasks, user: CurrentUser,
                db: Db) -> dict | JSONResponse:
    try:
        batch_id, ids = importer.start_prereq_batch(db, created_by=user.id,
                                                    program_slug=body.program_slug)
    except importer.ImportRefused as exc:
        return _refused(exc)
    tasks.add_task(_run_jobs, request.app.state, ids)
    return {"batch_id": batch_id, "count": len(ids)}


@router.get("/imports/{import_id}", response_model=None, responses=ok(ImportRow))
def get_import(import_id: int, db: Db) -> dict | JSONResponse:
    row = db.get(RuleImport, import_id)
    if row is None:
        return error_response(404, "not_found", "Not found.")
    return _import_row(row)


@router.get("/imports", response_model=None, responses=ok(list[ImportRow]))
def list_imports(db: Db, batch_id: Annotated[str, Query(max_length=36)]) -> list[dict]:
    rows = db.execute(select(RuleImport).where(RuleImport.batch_id == batch_id)
                      .order_by(RuleImport.id)).scalars()
    return [_import_row(r) for r in rows]
