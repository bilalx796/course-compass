"""The loose response schema for rule imports (docs/spec.md, AI pipeline → Import prompt).

Gemini's response schema cannot express everything `validate()` checks (one id namespace, options
that depend on a node's type, bounds), so this is deliberately permissive: the arrays the model
fills, each item an object with `id` and `type` and every other field optional. It guarantees
parseable JSON of the right outline; `validate()` does the real checking. A test checks that every
field of the Pydantic document models appears here, so the two cannot drift apart.
"""

from __future__ import annotations

from typing import Any

NODE_TYPES = ["course", "all_of", "n_of", "credits", "from_set", "pool", "manual"]
CONSTRAINT_TYPES = ["gpa", "credits", "totals"]

_STR = {"type": "string"}
_INT = {"type": "integer"}
_NUM = {"type": "number"}
_BOOL = {"type": "boolean"}
_STRS = {"type": "array", "items": _STR}
_NULL_STR = {"type": ["string", "null"]}


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


NODE = _obj({
    "id": _STR, "parent": _NULL_STR, "order": _INT, "type": {"type": "string", "enum": NODE_TYPES},
    "label": _STR, "source_quote": _STR, "unsure": _BOOL, "unsure_reason": _NULL_STR,
    "min_grade": _NULL_STR,
    "caps": {"type": "array", "items": _obj({"set": _STR, "max_courses": _INT})},
    "share_with": {"type": "array", "items": _obj({"node": _STR, "courses": _STRS})},
    "totals_once": _BOOL,
    "code": _STR, "allow_concurrent": _BOOL, "n": _INT, "min_credits": _NUM, "min_courses": _INT,
    "child_limits": {"type": "array", "items": _obj({"child": _STR, "min_credits": _NUM,
                                                       "max_credits": _NUM})},
    "set": _STR, "text": _STR, "assume_unmet": _BOOL,
}, ["id", "type"])

COURSE_SET = _obj({
    "id": _STR, "label": _STR, "source_quote": _STR, "courses": _STRS,
    "filter": _obj({"subjects": _STRS, "number_min": _INT, "number_max": _INT,
                    "exclude": _STRS}),
    "union": _STRS,
}, ["id"])

CONSTRAINT = _obj({
    "id": _STR, "type": {"type": "string", "enum": CONSTRAINT_TYPES}, "label": _STR,
    "set": _STR, "min_gpa": _NUM, "residence_only": _BOOL, "min_credits": _NUM,
    "min_courses": _INT, "source_quote": _STR, "unsure": _BOOL, "unsure_reason": _NULL_STR,
}, ["id", "type"])

NOTE = _obj({"id": _STR, "text": _STR, "source_quote": _STR}, ["id"])

PROGRAM_SCHEMA = _obj({
    "eligibility": _obj({"not_with": _STRS}),
    "letter_grades_only": _BOOL,
    "count_repeats_once": _STRS,
    "course_sets": {"type": "array", "items": COURSE_SET},
    "requirements": {"type": "array", "items": NODE},
    "to_declare": {"type": "array", "items": NODE},
    "constraints": {"type": "array", "items": CONSTRAINT},
    "notes": {"type": "array", "items": NOTE},
}, ["requirements"])

PREREQ_SCHEMA = _obj({"nodes": {"type": "array", "items": NODE}}, ["nodes"])

# What the model fills; everything else in the document comes from code (Import flow, step 5).
PROGRAM_KEYS = tuple(PROGRAM_SCHEMA["properties"])
