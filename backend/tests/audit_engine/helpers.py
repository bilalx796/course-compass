"""Builders for engine tests.

ILLUSTRATIVE ONLY: every document these build is made up to exercise the engine. None of them is a
UW–Madison requirement, even where a real course code is used. Real program rules live in
`backend/data/rules/programs/` and come from guide.wisc.edu.
"""

from __future__ import annotations

from typing import Any

from audit_engine.models import CourseFacts, PublishedRules, RecordEntry


def node(id: str, type: str, parent: str | None = None, order: int = 1, **extra: Any) -> dict:
    n = {
        "id": id,
        "parent": parent,
        "order": order,
        "type": type,
        "label": extra.pop("label", id),
        "source_quote": "illustrative",
        "unsure": False,
        "unsure_reason": None,
    }
    n.update(extra)
    if n["unsure"] and n["unsure_reason"] is None:
        n["unsure_reason"] = "illustrative"
    return n


def course(id: str, code: str, parent: str | None = None, order: int = 1, **extra: Any) -> dict:
    return node(id, "course", parent, order, code=code, **extra)


def all_of(id: str, parent: str | None = None, order: int = 1, **extra: Any) -> dict:
    return node(id, "all_of", parent, order, **extra)


def n_of(id: str, n: int, parent: str | None = None, order: int = 1, **extra: Any) -> dict:
    return node(id, "n_of", parent, order, n=n, **extra)


def manual(id: str, parent: str | None = None, order: int = 1, **extra: Any) -> dict:
    return node(id, "manual", parent, order, text=extra.pop("text", f"{id} (checked by hand)"),
                **extra)


def from_set(id: str, set: str, parent: str | None = None, order: int = 1, **extra: Any) -> dict:
    return node(id, "from_set", parent, order, set=set, **extra)


def credits(id: str, min_credits: float, parent: str | None = None, order: int = 1,
            **extra: Any) -> dict:
    return node(id, "credits", parent, order, min_credits=min_credits, **extra)


def course_set(id: str, label: str | None = None, **kind: Any) -> dict:
    return {"id": id, "label": label or id, "source_quote": "illustrative", **kind}


def gpa(id: str, set: str, min_gpa: float = 2.0, residence_only: bool = False,
        min_credits: float | None = None, **extra: Any) -> dict:
    return {"id": id, "type": "gpa", "label": extra.pop("label", id), "set": set,
            "min_gpa": min_gpa, "residence_only": residence_only, "min_credits": min_credits,
            "source_quote": "illustrative", "unsure": False, "unsure_reason": None, **extra}


def credits_rule(id: str, set: str, min_credits: float, residence_only: bool = False) -> dict:
    return {"id": id, "type": "credits", "label": id, "set": set, "min_credits": min_credits,
            "residence_only": residence_only, "source_quote": "illustrative", "unsure": False,
            "unsure_reason": None}


def program(requirements: list[dict], **extra: Any) -> PublishedRules:
    slug = extra.pop("slug", "illustrative")
    kind = extra.pop("type", "major")
    doc = {
        "schema_version": 1,
        "kind": "program",
        "program": {
            "slug": slug,
            "name": extra.pop("name", f"Illustrative {slug}"),
            "declared_name": extra.pop("declared_name", "Other major"),
            "type": kind,
            "catalog_year": "2026-27",
            "source_url": "https://guide.wisc.edu/illustrative/",
            "scope_note": "Illustrative test document, not a real program.",
        },
        "eligibility": {"not_with": extra.pop("not_with", [])},
        "letter_grades_only": extra.pop("letter_grades_only", False),
        "max_shared_credits": None,
        "requirements": requirements,
    }
    doc.update(extra)
    return PublishedRules.model_validate({"document": doc, "version": 1})


def facts(course_id: str, *codes: str, repeatable: bool = False, credits_min: float = 3,
          credits_max: float = 3, has_requisites: bool = False) -> CourseFacts:
    return CourseFacts(
        course_id=course_id,
        codes=list(codes) or [course_id],
        repeatable=repeatable,
        credits_min=credits_min,
        credits_max=credits_max,
        has_requisites=has_requisites,
    )


def catalog(*items: CourseFacts) -> dict[str, CourseFacts]:
    return {f.course_id: f for f in items}


def entry(course_id: str, grade: str | None = "B", term: str = "1272", status: str | None = None,
          at_uw: bool = True, credits: float = 3) -> RecordEntry:
    if status is None:
        status = "completed" if grade is not None else "in_progress"
    return RecordEntry(course_id=course_id, term=term, status=status, grade=grade,
                       credits=credits, at_uw=at_uw)
