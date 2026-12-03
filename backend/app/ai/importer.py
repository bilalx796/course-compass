"""AI rule import: pasted Guide text or a course's requisites text → a draft rule document
(docs/spec.md, AI pipeline → Import flow, Import prompt).

The model only drafts. Code builds the document (the `program` block comes from the admin's form),
`validate()` checks it, and nothing is used until an admin approves it in `rules_store`.

Jobs run in FastAPI background tasks in the one uvicorn worker. At most 3 at once: a single import
is one job, a whole prerequisite batch is one job.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, get_args

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import rules_store
from app.ai.client import ModelClient, ModelUnavailable, get_client
from app.ai.guards import find_instruction_lines, wrap_untrusted
from app.ai.import_schema import PREREQ_SCHEMA, PROGRAM_KEYS, PROGRAM_SCHEMA
from app.config import get_settings
from app.courses import codes_of, lookup_code
from app.models import Course, RuleImport, RuleVersion
from app.users import program_names, utcnow
from audit_engine import rules as R
from audit_engine.models import ValidationError
from audit_engine.validate import named_codes, normalize_quote, validate
from catalog.codes import codes_in_text, split_code, subject_shorts

PROMPTS = Path(__file__).parent / "prompts"
PROMPT_VERSION = {"program": "rule_import_program.v1", "prereq": "rule_import_prereq.v1"}
MAX_JOBS = 3
MAX_SOURCE = 40_000
TIMEOUT_S = 120
BATCH_GAP_S = 1.0
TOO_MANY = "Too many imports running; try again in a minute."
INTERRUPTED = "interrupted by a server restart"
Kind = Literal["program", "prereq"]

_start_lock = threading.Lock()  # one process (one uvicorn worker), so a process lock is enough


class ImportRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# --- prompts --------------------------------------------------------------------------------


def _type(prop: dict) -> str:
    if "const" in prop:
        return json.dumps(prop["const"])
    if "enum" in prop:
        return " | ".join(json.dumps(v) for v in prop["enum"])
    if "anyOf" in prop:
        return " or ".join(_type(p) for p in prop["anyOf"])
    if "$ref" in prop:
        return "object"
    t = prop.get("type", "any")
    if t == "array":
        return f"list of {_type(prop.get('items', {}))}"
    bounds = []
    if "maxLength" in prop:
        bounds.append(f"≤ {prop['maxLength']} chars")
    if "minimum" in prop:
        bounds.append(f"≥ {prop['minimum']}")
    if "exclusiveMinimum" in prop:
        bounds.append(f"> {prop['exclusiveMinimum']}")
    return f"{t} ({', '.join(bounds)})" if bounds else t


def _describe(model: type) -> str:
    """The model's fields and their types, from the Pydantic models' own JSON schema."""
    schema = model.model_json_schema()
    required = set(schema.get("required", []))
    return "; ".join(f"{name}{'' if name in required else '?'}: {_type(prop)}"
                     for name, prop in schema["properties"].items())


@lru_cache
def format_description(kind: Kind) -> str:
    node_types = [R.CourseNode, R.AllOfNode, R.NOfNode, R.ManualNode]
    if kind == "program":
        node_types += [R.CreditsNode, R.FromSetNode]
    lines = [f"- Node type `{m.model_fields['type'].annotation.__args__[0]}`: {_describe(m)}"
             for m in node_types]
    if kind == "program":
        lines += [f"- Course set: {_describe(R.CourseSet)} (exactly one of courses, filter, "
                  f"union; filter is {_describe(R.SetFilter)})",
                  f"- Constraint `gpa`: {_describe(R.GpaConstraint)}",
                  f"- Constraint `credits`: {_describe(R.CreditsConstraint)}",
                  f"- Note: {_describe(R.Note)}",
                  f"- Grades for min_grade: {', '.join(get_args(R.MinGrade))}"]
    return "\n".join(lines)


@lru_cache
def system_prompt(kind: Kind) -> str:
    text = (PROMPTS / f"{PROMPT_VERSION[kind]}.md").read_text()
    text = text.replace("{format}", format_description(kind))
    if kind == "program":
        examples = PROMPTS / "examples"
        text = text.replace("{example_input}",
                            (examples / "illustrative_program.txt").read_text().strip())
        text = text.replace("{example_output}",
                            (examples / "illustrative_program.json").read_text().strip())
    return text


def _wrap(kind: Kind, source_text: str) -> str:
    return wrap_untrusted("guide_text" if kind == "program" else "requisites_text", source_text)


def repair_message(kind: Kind, source_text: str, previous: str, errors: list[str]) -> str:
    listed = "\n".join(f"- {e}" for e in errors)
    return (f"{_wrap(kind, source_text)}\n\nYour previous output had problems. Return the "
            f"corrected full output, following every rule.\n\nPrevious output:\n"
            f"{wrap_untrusted('previous_output', previous)}\n\nProblems:\n{listed}")


# --- assemble and check (steps 5–6) ---------------------------------------------------------


@dataclass
class Attempt:
    document: dict | None  # None when the output was not a JSON object
    errors: list[str]

    @property
    def score(self) -> float:
        return float("inf") if self.document is None else len(self.errors)


def assemble(kind: Kind, raw: str, *, program_form: dict | None = None,
             course_code: str | None = None) -> dict | None:
    """The document built by code around the model's output, or None if it isn't a JSON object."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if kind == "program":
        doc: dict[str, Any] = {"schema_version": 1, "kind": "program", "program": program_form,
                               "max_shared_credits": None}
        defaults = {"eligibility": {"not_with": []}, "letter_grades_only": False,
                    "count_repeats_once": [], "course_sets": [], "requirements": [],
                    "to_declare": [], "constraints": [], "notes": []}
        for key in PROGRAM_KEYS:  # only these come from the model; its `program` is ignored
            doc[key] = data.get(key, defaults[key])
        return doc
    return {"schema_version": 1, "kind": "prereq", "course": course_code,
            "nodes": data.get("nodes", [])}


def note_missing_courses(nodes: Any, source_text: str, resolve: Callable[[str], str | None]
                         ) -> Any:
    """A prerequisite's `course` nodes whose course our catalog lacks, as `manual` notices
    (docs/spec.md, Program rules → Courses not in our catalog). Only for codes the text itself
    names: any other unknown code stays a `course` node, so validation reports it."""
    if not isinstance(nodes, list) or not all(isinstance(n, dict) for n in nodes):
        return nodes  # validation reports the shape
    named = codes_in_text(source_text)

    def missing(n: dict) -> bool:
        code = n.get("code")
        return n.get("type") == "course" and isinstance(code, str) and code in named \
            and resolve(code) is None

    gone = [missing(n) for n in nodes]
    any_of = {n.get("id") for n in nodes if n.get("type") == "n_of"}
    # Groups with an alternative we do know; without one, "assume unmet" would fail everyone.
    has_other = {n.get("parent") for n, g in zip(nodes, gone, strict=True) if not g}
    out = []
    for n, g in zip(nodes, gone, strict=True):
        if g:
            in_full = split_code(n["code"])[0] in subject_shorts()
            where = "not in the current catalog" if in_full else "not in our course data"
            kept = {k: v for k, v in n.items()
                    if k not in ("code", "min_grade", "allow_concurrent")}
            n = {**kept, "type": "manual", "text": f"{n['code']} ({where})",
                 "assume_unmet": in_full and n.get("parent") in any_of & has_other}
        out.append(n)
    return out


def check(db: Session, kind: Kind, raw: str, source_text: str, **form: Any) -> Attempt:
    doc = assemble(kind, raw, **form)
    if doc is None:
        return Attempt(None, ["The output is not a JSON object."])
    resolve = rules_store.make_resolve(db)
    if kind == "prereq":
        doc["nodes"] = note_missing_courses(doc["nodes"], source_text, resolve)
    errors = validate(doc, source_text, resolve, subject_shorts(),
                      program_names())
    return Attempt(doc, [_text(e) for e in errors])


def _text(e: ValidationError) -> str:
    return f"{e.where}: {e.message}" if e.where else e.message


# --- starting jobs (steps 1–2) --------------------------------------------------------------


def _active_jobs(db: Session) -> int:
    return db.execute(select(func.count(func.distinct(
        func.coalesce(RuleImport.batch_id, RuleImport.id))))
        .where(RuleImport.status.in_(["queued", "running"]))).scalar() or 0


def _new_row(kind: Kind, source_text: str, created_by: int, status: str, **owner: Any
             ) -> RuleImport:
    return RuleImport(kind=kind, source_text=source_text, status=status,
                      model_id=get_settings().gemini_model, prompt_version=PROMPT_VERSION[kind],
                      created_by=created_by, created_at=utcnow(), **owner)


def check_program_form(form: dict) -> dict:
    """The form's program block, checked with the document's own field rules."""
    try:
        return R.ProgramInfo.model_validate(form).model_dump()
    except Exception as exc:
        raise ImportRefused(422, "validation_error", f"The program form is not valid: {exc}") \
            from exc


def start_program_import(db: Session, *, created_by: int, program_form: dict,
                         source_text: str) -> int:
    form = check_program_form(program_form)
    if not 1 <= len(normalize_quote(source_text)) <= MAX_SOURCE:
        raise ImportRefused(422, "validation_error",
                            f"Paste 1–{MAX_SOURCE:,} characters of Guide text.")
    with _start_lock:
        if _active_jobs(db) >= MAX_JOBS:
            raise ImportRefused(429, "rate_limited", TOO_MANY)
        row = _new_row("program", source_text, created_by, "running",
                       program_slug=form["slug"], program_form=form)
        db.add(row)
        db.commit()
    return row.id


def _requisites(db: Session, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise ImportRefused(404, "not_found", "Not found.")
    if not (course.requisites_text or "").strip():
        raise ImportRefused(409, "conflict", "This course lists no prerequisites, so it needs "
                                             "no document.")
    return course


def start_prereq_import(db: Session, *, created_by: int, course_id: str) -> int:
    course = _requisites(db, course_id)
    with _start_lock:
        if _active_jobs(db) >= MAX_JOBS:
            raise ImportRefused(429, "rate_limited", TOO_MANY)
        row = _new_row("prereq", course.requisites_text or "", created_by, "running",
                       course_id=course_id)
        db.add(row)
        db.commit()
    return row.id


def batch_courses(db: Session, program_slug: str) -> list[Course]:
    """Courses named in the program's published document that have requisites text and no draft
    or published prerequisite document yet."""
    rules = rules_store.published_program(db, program_slug)
    if rules is None:
        raise ImportRefused(404, "not_found", "That program has no published document.")
    out, seen = [], set()
    for code in named_codes(rules.document):  # type: ignore[arg-type]
        course = lookup_code(db, code)
        if course is None or course.course_id in seen or not (course.requisites_text or "").strip():
            continue
        seen.add(course.course_id)
        has_doc = db.execute(select(RuleVersion.id).where(
            RuleVersion.course_id == course.course_id,
            RuleVersion.status.in_(["draft", "published"]))).first()
        if not has_doc:
            out.append(course)
    return out


def start_prereq_batch(db: Session, *, created_by: int, program_slug: str
                       ) -> tuple[str, list[int]]:
    courses = batch_courses(db, program_slug)
    if not courses:
        raise ImportRefused(409, "conflict", "Every named course already has a prerequisite "
                                             "document or lists no prerequisites.")
    batch_id = str(uuid.uuid4())
    with _start_lock:
        if _active_jobs(db) >= MAX_JOBS:
            raise ImportRefused(429, "rate_limited", TOO_MANY)
        rows = [_new_row("prereq", c.requisites_text or "", created_by, "queued",
                         course_id=c.course_id, batch_id=batch_id) for c in courses]
        db.add_all(rows)
        db.commit()
    return batch_id, [r.id for r in rows]


# --- running a job (steps 3–8) --------------------------------------------------------------


def run_import(db: Session, import_id: int, client: ModelClient | None = None) -> RuleImport:
    """Runs one import to `succeeded` (with a draft) or `failed`. Never raises for model trouble."""
    row = db.get(RuleImport, import_id)
    assert row is not None
    client = client or get_client()
    kind: Kind = row.kind  # type: ignore[assignment]
    row.status = "running"
    row.instruction_flags = [f.__dict__ for f in find_instruction_lines(row.source_text)]
    db.commit()

    form: dict[str, Any] = ({"program_form": row.program_form} if kind == "program"
                            else {"course_code": codes_of(db, row.course_id or "")[0]})
    schema = PROGRAM_SCHEMA if kind == "program" else PREREQ_SCHEMA
    outputs: list[str] = []
    kept: Attempt | None = None
    totals = {"in": 0, "out": 0, "ms": 0}

    def call(user: str) -> str | None:
        try:
            r = client.generate_json(system=system_prompt(kind), user=user, schema=schema,
                                     timeout_s=TIMEOUT_S, temperature=0)
        except ModelUnavailable as exc:
            row.error = f"The model is unavailable ({exc.reason})."
            return None
        outputs.append(r.text)
        row.model_id = r.model_id
        totals["in"] += r.input_tokens or 0
        totals["out"] += r.output_tokens or 0
        totals["ms"] += r.latency_ms
        return r.text

    first_text = call(_wrap(kind, row.source_text))
    if first_text is not None:
        kept = check(db, kind, first_text, row.source_text, **form)
        if kept.errors:  # step 7: repair, once
            second_text = call(repair_message(kind, row.source_text, first_text, kept.errors))
            if second_text is not None:
                repaired = check(db, kind, second_text, row.source_text, **form)
                if repaired.score <= kept.score:  # ties go to the repaired one
                    kept = repaired
                row.error = None

    row.raw_outputs = outputs
    row.input_tokens, row.output_tokens, row.latency_ms = totals["in"], totals["out"], totals["ms"]
    row.finished_at = utcnow()
    if kept is None or kept.document is None:
        row.status = "failed"
        if kept is not None:
            row.error = "The model's output was not valid JSON (twice)." if len(outputs) == 2 \
                else "The model's output was not valid JSON."
        db.commit()
        return row

    draft = rules_store.create_draft(
        db, kind=kind, document=kept.document, source_text=row.source_text,
        program_slug=row.program_slug, course_id=row.course_id, created_by=row.created_by,
        created_from_import_id=row.id)
    row.status, row.draft_version_id, row.error = "succeeded", draft.id, None
    db.commit()
    return row


def run_safely(db: Session, import_id: int, client: ModelClient | None = None) -> None:
    """`run_import`, but an unexpected error marks the import failed instead of leaving it
    `running` until the next restart."""
    try:
        run_import(db, import_id, client)
    except Exception as exc:
        db.rollback()
        row = db.get(RuleImport, import_id)
        if row is not None and row.status in ("queued", "running"):
            row.status, row.finished_at = "failed", utcnow()
            row.error = f"The import stopped unexpectedly ({type(exc).__name__})."
            db.commit()


def run_batch(db: Session, import_ids: list[int], client: ModelClient | None = None,
              sleep: Callable[[float], None] = time.sleep) -> None:
    """A prerequisite batch: one at a time, at least 1 s apart."""
    for i, import_id in enumerate(import_ids):
        if i:
            sleep(BATCH_GAP_S)
        run_safely(db, import_id, client)


def fail_interrupted(db: Session) -> int:
    """At start-up: every import still queued or running failed with the restart."""
    result = db.execute(update(RuleImport).where(RuleImport.status.in_(["queued", "running"]))
                        .values(status="failed", error=INTERRUPTED, finished_at=utcnow()))
    db.commit()
    return result.rowcount or 0
