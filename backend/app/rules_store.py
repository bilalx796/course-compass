"""Rule documents in MySQL: drafts, approval, seeding and export (docs/spec.md, Program rules →
Lifecycle and storage, Seeded rule files; AI pipeline → Review screen).

Statuses: draft → published → superseded, or draft → discarded. Only one published version per
program or course (a unique generated column). The pure engine never touches the database; this
module hands it `PublishedRules` and a `resolve` built on the course lookups.

`python -m app.rules_store seed` runs at start-up after `course_import load`;
`python -m app.rules_store export` writes every published document to `backend/data/rules/`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.guards import find_instruction_lines
from app.courses import codes_of, lookup_code, lookup_codes
from app.models import Course, Program, RuleVersion
from app.users import program_names, utcnow
from audit_engine.models import PublishedRules, ValidationError
from audit_engine.rules import PrereqDocument, ProgramDocument
from audit_engine.validate import codes_to_resolve, node_lists, normalize_quote, validate
from catalog.codes import subject_shorts

log = logging.getLogger("app.rules_store")
RULES_DIR = Path(__file__).resolve().parents[1] / "data" / "rules"
OVERLAP_MESSAGE = ("This rule quotes text that looks like an instruction to the AI. Check it "
                   "against the Guide page.")
Kind = Literal["program", "prereq"]


class StoreError(Exception):
    """A refused change; `status` is the HTTP status the API answers with."""

    def __init__(self, status: int, code: str, message: str, errors: list | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.errors = status, code, message, errors or []


# --- hashing and files ----------------------------------------------------------------------


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash(document: Any, source_text: str) -> str:
    """SHA-256 of the canonical JSON of {"document", "source_text"} (keys sorted, no spaces)."""
    return hashlib.sha256(canonical({"document": document, "source_text": source_text})
                          .encode()).hexdigest()


def seed_path(rules_dir: Path, kind: Kind, owner: str) -> Path:
    if kind == "program":
        return rules_dir / "programs" / f"{owner}.json"
    return rules_dir / "prereqs" / f"{owner.replace(' ', '_')}.json"


# --- course lookups for validate() ----------------------------------------------------------


def make_resolve(db: Session) -> Callable[[str], str | None]:
    """A course_id for an active course, "inactive" if only inactive ones carry the code, else
    None (docs/spec.md, Validation → `resolve`)."""
    def resolve(code: str) -> str | None:
        active = lookup_code(db, code)
        if active is not None:
            return active.course_id
        return "inactive" if lookup_codes(db, code) else None
    return resolve


# --- validation and warnings ----------------------------------------------------------------


@dataclass
class Review:
    errors: list[ValidationError] = field(default_factory=list)
    unsure: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    @property
    def warning_keys(self) -> set[str]:
        return {w["key"] for w in self.warnings}


def overlap_warnings(document: Any, source_text: str) -> list[dict]:
    """A node whose source_quote overlaps a flagged instruction-like sentence gets a warning.

    Every occurrence of the quote in the normalized source text counts.
    """
    flags = find_instruction_lines(source_text)
    if not flags or not isinstance(document, dict):
        return []
    source = normalize_quote(source_text)
    out, seen = [], set()
    for node in _iter_nodes(document):
        quote = normalize_quote(str(node.get("source_quote") or ""))
        if not quote:
            continue
        start = source.find(quote)
        while start != -1:
            end = start + len(quote)
            if any(f.start < end and start < f.end for f in flags):
                key = f"{node.get('id')}:instruction_overlap"
                if key not in seen:
                    seen.add(key)
                    out.append({"key": key, "node_id": node.get("id"), "message": OVERLAP_MESSAGE})
                break
            start = source.find(quote, start + 1)
    return out


def _iter_nodes(document: dict):
    for name in ("requirements", "to_declare", "nodes"):
        for node in document.get(name) or []:
            if isinstance(node, dict):
                yield node


def review(db: Session, document: Any, source_text: str) -> Review:
    errors = validate(document, source_text, make_resolve(db), subject_shorts(), program_names())
    unsure = []
    if not any(e.check == "shape" for e in errors):
        model = ProgramDocument if document.get("kind") == "program" else PrereqDocument
        doc = model.model_validate(document)
        for name, nodes in node_lists(doc).items():
            unsure += [{"where": f"{name}[{i}]", "id": n.id, "reason": n.unsure_reason}
                       for i, n in enumerate(nodes) if n.unsure]
        for i, c in enumerate(getattr(doc, "constraints", [])):
            if c.unsure:
                unsure.append({"where": f"constraints[{i}]", "id": c.id,
                               "reason": c.unsure_reason})
    return Review(errors=errors, unsure=unsure,
                  warnings=overlap_warnings(document, source_text))


# --- drafts ---------------------------------------------------------------------------------


def _owner(kind: Kind, program_slug: str | None, course_id: str | None) -> dict:
    if kind == "program" and program_slug and not course_id:
        return {"program_slug": program_slug, "course_id": None}
    if kind == "prereq" and course_id and not program_slug:
        return {"program_slug": None, "course_id": course_id}
    raise StoreError(422, "validation_error", "A draft is for one program or one course.")


def _next_version(db: Session, owner: dict) -> int:
    col = RuleVersion.program_slug if owner["program_slug"] else RuleVersion.course_id
    value = owner["program_slug"] or owner["course_id"]
    current = db.execute(select(func.max(RuleVersion.version)).where(col == value)).scalar()
    return (current or 0) + 1


def _check_owner_matches(kind: Kind, owner: dict, document: Any, db: Session) -> None:
    if not isinstance(document, dict):
        return
    if kind == "program":
        slug = (document.get("program") or {}).get("slug")
        if slug is not None and slug != owner["program_slug"]:
            raise StoreError(422, "validation_error",
                             "The document's program.slug must match the draft's program.")
    else:
        code = document.get("course")
        if code is not None and code not in codes_of(db, owner["course_id"]):
            raise StoreError(422, "validation_error",
                             "The document's course must be this draft's course.")


def create_draft(db: Session, *, kind: Kind, document: Any, source_text: str,
                 program_slug: str | None = None, course_id: str | None = None,
                 created_by: int | None = None, created_from_import_id: int | None = None
                 ) -> RuleVersion:
    """A new draft with version = 1 + the highest for that program or course. If two drafts race
    for the same number, the loser retries once."""
    owner = _owner(kind, program_slug, course_id)
    if kind == "prereq":
        course = db.get(Course, course_id)
        if course is None:
            raise StoreError(404, "not_found", "Not found.")
        if not (course.requisites_text or "").strip():
            raise StoreError(409, "conflict", "This course lists no prerequisites, so it needs "
                                              "no document.")
    _check_owner_matches(kind, owner, document, db)
    for attempt in range(2):
        row = RuleVersion(kind=kind, version=_next_version(db, owner), status="draft",
                          document=document, source_text=source_text,
                          content_hash=content_hash(document, source_text),
                          created_from_import_id=created_from_import_id, created_by=created_by,
                          created_at=utcnow(), **owner)
        db.add(row)
        try:
            db.commit()
            return row
        except IntegrityError:
            db.rollback()
            if attempt == 1:
                raise
    raise AssertionError("unreachable")  # pragma: no cover


def _draft(db: Session, version_id: int) -> RuleVersion:
    row = db.get(RuleVersion, version_id)
    if row is None:
        raise StoreError(404, "not_found", "Not found.")
    if row.status != "draft":
        raise StoreError(409, "conflict", "Only a draft can be changed.")
    return row


def edit_draft(db: Session, version_id: int, document: Any, source_text: str) -> RuleVersion:
    """Updates a draft in place. Published rows are never edited."""
    row = _draft(db, version_id)
    owner = {"program_slug": row.program_slug, "course_id": row.course_id}
    _check_owner_matches(row.kind, owner, document, db)  # type: ignore[arg-type]
    row.document, row.source_text = document, source_text
    row.content_hash = content_hash(document, source_text)
    db.commit()
    return row


def discard_draft(db: Session, version_id: int) -> RuleVersion:
    row = _draft(db, version_id)
    row.status = "discarded"
    db.commit()
    return row


def _published_for(db: Session, program_slug: str | None,
                   course_id: str | None) -> RuleVersion | None:
    col = RuleVersion.program_slug if program_slug else RuleVersion.course_id
    return db.execute(select(RuleVersion).where(
        col == (program_slug or course_id), RuleVersion.status == "published")
    ).scalar_one_or_none()


def _published(db: Session, row: RuleVersion) -> RuleVersion | None:
    return _published_for(db, row.program_slug, row.course_id)


# --- approval -------------------------------------------------------------------------------


def approve(db: Session, version_id: int, *, approved_by: int | None,
            acknowledged_warnings: list[str] | None, seed: bool = False) -> RuleVersion:
    """Publishes a draft in one transaction (docs/spec.md, Lifecycle step 4).

    `seed=True` is start-up seeding: inactive-course errors are warnings, and the tick check is
    skipped (the file was reviewed in its MR); found overlap warnings are stored anyway.
    """
    row = _draft(db, version_id)
    current = _published(db, row)
    if current is not None and row.version < current.version:
        raise StoreError(409, "conflict",
                         "A newer version is published — start a new draft from it.")
    result = review(db, row.document, row.source_text)
    blocking = [e for e in result.errors if not (seed and e.check == "inactive_course")]
    if blocking:
        raise StoreError(422, "validation_error", "Fix the validation errors before approving.",
                         [e.model_dump() for e in blocking])
    for e in result.errors:
        log.warning("rule %s v%s: %s at %s (seeded anyway)", row.program_slug or row.course_id,
                    row.version, e.message, e.where)
    if not seed and set(acknowledged_warnings or []) != result.warning_keys:
        raise StoreError(422, "warnings_not_confirmed",
                         "Confirm each highlighted rule before approving.")
    if seed and result.warnings:
        log.warning("rule %s v%s: instruction-like text in %s", row.program_slug or row.course_id,
                    row.version, sorted(result.warning_keys))

    model = ProgramDocument if row.kind == "program" else PrereqDocument
    doc = model.model_validate(row.document)
    row.resolved_codes = {code: [c.course_id for c in lookup_codes(db, code)]
                          for code in _all_codes(doc)}
    if current is not None:
        current.status = "superseded"
        db.flush()  # the unique published_key must be free before this row takes it
    row.status, row.approved_by, row.approved_at = "published", approved_by, utcnow()
    row.acknowledged_warnings = sorted(result.warning_keys) if result.warnings else None
    db.flush()
    if isinstance(doc, ProgramDocument):
        _update_program(db, doc, row)
    db.commit()
    return row


def _all_codes(doc: ProgramDocument | PrereqDocument) -> list[str]:
    return sorted({code for _, code in codes_to_resolve(doc)})


def _update_program(db: Session, doc: ProgramDocument, row: RuleVersion) -> None:
    """The document is the source of truth; `programs` is a lookup copy."""
    p = doc.program
    program = db.execute(select(Program).where(Program.slug == p.slug)).scalar_one_or_none()
    if program is None:
        program = Program(slug=p.slug)
        db.add(program)
    program.name, program.type, program.catalog_year = p.name, p.type, p.catalog_year
    program.source_url, program.published_version_id = p.source_url, row.id


# --- reading published rules for the engine -------------------------------------------------


def published_programs(db: Session) -> list[PublishedRules]:
    rows = db.execute(select(RuleVersion).where(
        RuleVersion.kind == "program", RuleVersion.status == "published")
        .order_by(RuleVersion.program_slug)).scalars()
    return [PublishedRules(document=r.document, version=r.version) for r in rows]


def published_program(db: Session, slug: str) -> PublishedRules | None:
    row = db.execute(select(RuleVersion).where(
        RuleVersion.program_slug == slug, RuleVersion.status == "published")).scalar_one_or_none()
    return PublishedRules(document=row.document, version=row.version) if row else None


def published_prereq(db: Session, course_id: str) -> PublishedRules | None:
    row = db.execute(select(RuleVersion).where(
        RuleVersion.course_id == course_id, RuleVersion.status == "published")).scalar_one_or_none()
    return PublishedRules(document=row.document, version=row.version) if row else None


# --- export and seeding ---------------------------------------------------------------------


def export_file(row: RuleVersion) -> dict:
    if row.status != "published":
        raise StoreError(409, "conflict", "Only a published version can be exported.")
    return {"format": 1, "content_hash": content_hash(row.document, row.source_text),
            "document": row.document, "source_text": row.source_text}


def export_name(db: Session, row: RuleVersion) -> str:
    owner = row.program_slug or codes_of(db, row.course_id or "")[0]
    return seed_path(Path("."), row.kind, owner).as_posix()  # type: ignore[arg-type]


def export_all(db: Session, rules_dir: Path = RULES_DIR) -> list[Path]:
    written = []
    rows = db.execute(select(RuleVersion).where(RuleVersion.status == "published")).scalars()
    for row in rows:
        path = rules_dir / export_name(db, row)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(export_file(row), indent=2, ensure_ascii=False) + "\n")
        written.append(path)
    return written


class SeedError(Exception):
    """A seed file that must stop start-up, like a bad course snapshot."""


def seed(db: Session, rules_dir: Path = RULES_DIR) -> dict[str, int]:
    """Publishes every file in `rules_dir` whose hash differs from the published version's. The
    repo wins; superseded versions are never deleted."""
    counts = {"published": 0, "unchanged": 0}
    files = sorted((rules_dir / "programs").glob("*.json")) + \
        sorted((rules_dir / "prereqs").glob("*.json"))
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise SeedError(f"{path.name}: not valid JSON") from exc
        if data.get("format") != 1 or set(data) != {"format", "content_hash", "document",
                                                    "source_text"}:
            raise SeedError(f"{path.name}: not a format-1 seed file")
        document, source_text = data["document"], data["source_text"]
        if content_hash(document, source_text) != data["content_hash"]:
            raise SeedError(f"{path.name}: content_hash does not match; re-export it")
        kind = document.get("kind") if isinstance(document, dict) else None
        if kind == "program":
            owner = {"program_slug": (document.get("program") or {}).get("slug")}
        elif kind == "prereq":
            found = lookup_codes(db, str(document.get("course")))
            if not found:
                raise SeedError(f"{path.name}: no course carries {document.get('course')}")
            owner = {"course_id": found[0].course_id}
        else:
            raise SeedError(f"{path.name}: kind must be program or prereq")

        current = _published_for(db, owner.get("program_slug"), owner.get("course_id"))
        if current is not None and current.content_hash == data["content_hash"]:
            counts["unchanged"] += 1
            continue
        try:
            row = create_draft(db, kind=kind, document=document, source_text=source_text,
                               **owner)
            approve(db, row.id, approved_by=None, acknowledged_warnings=None, seed=True)
        except StoreError as exc:
            db.rollback()
            detail = "; ".join(f"{e['where']}: {e['message']}" for e in exc.errors) or exc.message
            raise SeedError(f"{path.name}: {detail}") from exc
        if current is not None:
            log.warning("seed %s: replaced published v%s (different hash) with v%s", path.name,
                        current.version, row.version)
        else:
            log.info("seed %s: published v%s", path.name, row.version)
        counts["published"] += 1
    _recheck_codes(db)
    return counts


def _recheck_codes(db: Session) -> None:
    """Logs, for admins, codes in published documents that no active course carries any more."""
    rows = db.execute(select(RuleVersion).where(RuleVersion.status == "published")).scalars()
    for row in rows:
        lost = sorted(code for code in (row.resolved_codes or {})
                      if lookup_code(db, code) is None)
        if lost:
            log.warning("rule %s v%s: no active course carries %s",
                        row.program_slug or row.course_id, row.version, ", ".join(lost))


def _main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if argv not in (["seed"], ["export"]):
        print("usage: python -m app.rules_store seed|export", file=sys.stderr)
        return 2
    from app.db import get_session

    db = next(get_session())
    try:
        if argv == ["seed"]:
            counts = seed(db)
            log.info("rule seed: published %(published)d, unchanged %(unchanged)d", counts)
        else:
            for path in export_all(db):
                print(path)
    except SeedError as exc:
        print(f"rule seed failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
