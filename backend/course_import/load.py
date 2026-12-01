"""`load`: snapshot files → MySQL, in one transaction (docs/spec.md, Course data import → Loading
into MySQL). Runs before the API server starts. No network code: this module must never import
`course_import.client` (a test checks)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Course as CourseRow
from app.models import CourseCode
from catalog import DATA_DIR
from catalog.snapshot import Course, read_snapshot

log = logging.getLogger("course_import.load")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_FIELDS = ("title", "credits_min", "credits_max", "description", "requisites_text",
           "typically_offered", "breadths", "level", "gen_ed", "ls_credit", "repeatable",
           "last_taught_term", "source_term", "active", "source")


class LoadError(Exception):
    pass


@dataclass
class LoadSummary:
    added: int = 0
    updated: int = 0
    deactivated: int = 0
    reactivated: int = 0

    def line(self) -> str:
        return (f"course load: added {self.added}, updated {self.updated}, "
                f"deactivated {self.deactivated}, reactivated {self.reactivated}")


def _values(c: Course, source: str) -> dict:
    return {
        "title": c.title, "credits_min": Decimal(str(c.credits_min)),
        "credits_max": Decimal(str(c.credits_max)), "description": c.description,
        "requisites_text": c.requisites_text, "typically_offered": c.typically_offered,
        "breadths": [b.model_dump() for b in c.breadths],
        "level": c.level.model_dump() if c.level else None,
        "gen_ed": c.gen_ed.model_dump() if c.gen_ed else None,
        "ls_credit": c.ls_credit.model_dump() if c.ls_credit else None,
        "repeatable": c.repeatable, "last_taught_term": c.last_taught_term,
        "source_term": c.source_term, "active": c.active, "source": source,
    }


def read_files(data_dir: Path) -> list[tuple[Course, str]]:
    """Both files, checked; a code active in both stops the load."""
    snapshot = read_snapshot(data_dir / "snapshot.json", ("enroll", "guide"))
    manual = read_snapshot(data_dir / "manual_courses.json", "manual")
    active = {code.code for c in snapshot.courses if c.active for code in c.codes}
    for c in manual.courses:
        for code in c.codes:
            if c.active and code.code in active:
                raise LoadError(f"{code.code} is active in both snapshot.json and "
                                "manual_courses.json; remove it from manual_courses.json")
    return [(c, snapshot.source) for c in snapshot.courses] + \
        [(c, "manual") for c in manual.courses]


def run_load(engine: Engine, data_dir: Path = DATA_DIR,
             now: datetime | None = None) -> LoadSummary:
    files = read_files(data_dir)
    stamp = (now or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None, microsecond=0)
    summary = LoadSummary()
    with Session(engine) as db, db.begin():  # all or nothing
        rows = {r.course_id: r for r in db.execute(select(CourseRow)).scalars()}
        in_files = set()
        for course, source in files:
            in_files.add(course.course_id)
            values = _values(course, source)
            imported = stamp
            if source != "manual" and course.fetched_at:
                imported = datetime.strptime(course.fetched_at, TIME_FORMAT)
            row = rows.get(course.course_id)
            if row is None:
                db.add(CourseRow(course_id=course.course_id, imported_at=imported, **values))
                summary.added += 1
            else:
                changed = any(getattr(row, k) != v for k, v in values.items())
                if not row.active and course.active:
                    summary.reactivated += 1
                elif row.active and not course.active:
                    summary.deactivated += 1
                elif changed:
                    summary.updated += 1
                if changed:
                    for k, v in values.items():
                        setattr(row, k, v)
                if source != "manual":
                    row.imported_at = imported
                elif changed:
                    row.imported_at = stamp  # manual: only when the values change
            db.flush()
            db.query(CourseCode).filter(CourseCode.course_id == course.course_id).delete()
            db.add_all(CourseCode(course_id=course.course_id, code=c.code,
                                  subject_short=c.subject_short, catalog_number=c.catalog_number,
                                  is_primary=c.is_primary) for c in course.codes)
        for cid, row in rows.items():  # never delete a course; deactivate it
            if cid not in in_files and row.active:
                row.active = False
                summary.deactivated += 1
        db.flush()
        _check_rules(db)
    log.info(summary.line())
    return summary


def _check_rules(db: Session) -> None:
    """Logs published rule documents that name a course that is now inactive."""
    if "rule_versions" not in inspect(db.get_bind()).get_table_names():
        return
    inactive = {cid for (cid,) in db.execute(text(
        "SELECT course_id FROM courses WHERE active = false"))}
    rows = db.execute(text("SELECT id, COALESCE(program_slug, course_id), resolved_codes "
                           "FROM rule_versions WHERE status = 'published'")).all()
    for version_id, owner, resolved in rows:
        if not resolved:
            continue
        resolved = resolved if isinstance(resolved, dict) else json.loads(resolved)
        hit = sorted(code for code, ids in resolved.items() if set(ids) & inactive)
        if hit:
            log.warning("rule version %s (%s) names inactive courses: %s", version_id, owner,
                        ", ".join(hit))
