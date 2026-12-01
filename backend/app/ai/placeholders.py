"""Placeholders and the bare-number check (docs/spec.md, AI pipeline → Checking the answer, step 1).

The model writes numbers only as placeholders; code fills them from engine results in the
`RunContext`. A sentence is **unverified** if a placeholder can't be filled, or if a digit or a
number word from *two* to *twenty* is left once course codes, term names, catalog years and years
are removed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from audit_engine.models import ProgramAudit
from catalog.codes import CODE_PATTERN

UNAVAILABLE = "[unavailable]"
STATUS_LABEL = {"satisfied": "Satisfied", "in_progress": "In progress",
                "needs_review": "Needs review", "not_yet": "Not yet"}

PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")
# The code pattern without its anchors, case-sensitive: only full codes with their subject.
CODE_IN_TEXT = re.compile(CODE_PATTERN.pattern.lstrip("^").rstrip("$"))
TERM_NAME = re.compile(r"\b(Fall|Spring|Summer) \d{4}\b")
CATALOG_YEAR = re.compile(r"\b\d{4}[-–]\d{2}\b")
YEAR = re.compile(r"\b20\d{2}\b")
NUMBER_WORD = re.compile(r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                         r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
                         r"twenty)\b", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?]) +|\n+")


@dataclass(frozen=True)
class Stores:
    audits: dict[str, ProgramAudit]
    plan_rerun: dict[str, ProgramAudit]
    plan_terms: int | None  # terms in the kept draft plan; None if no plan was kept
    plan_credits: dict[str, float]  # term code → planned credits


def _num(x: float | int) -> str:
    return str(int(x)) if float(x).is_integer() else f"{float(x):g}"


def _program_field(a: ProgramAudit, what: str, *, catalog_year: bool) -> str | None:
    if what == "x":
        return str(a.x_of_y.x)
    if what == "y":
        return str(a.x_of_y.y)
    if what == "courses_remaining":
        return str(a.courses_remaining)
    if what == "status":
        return STATUS_LABEL[a.status]
    if what == "catalog_year" and catalog_year:
        return a.catalog_year
    return None


def _requirement_status(a: ProgramAudit, requirement_id: str) -> str | None:
    for node in [*a.requirements, *a.to_declare]:
        if node.id == requirement_id:
            return STATUS_LABEL[node.status]
    return None


def resolve(inner: str, s: Stores) -> str | None:
    """One placeholder's value, or None if it is malformed or names something not computed."""
    parts = inner.strip().split(":")
    match parts:
        case ["audit", slug, what] if slug in s.audits:
            return _program_field(s.audits[slug], what, catalog_year=True)
        case ["req", slug, requirement_id, "status"] if slug in s.audits:
            return _requirement_status(s.audits[slug], requirement_id)
        case ["plan", "terms"] if s.plan_terms is not None:
            return str(s.plan_terms)
        case ["plan", "credits", term] if term in s.plan_credits:
            return _num(s.plan_credits[term])
        case ["plan", slug, what] if slug in s.plan_rerun:
            return _program_field(s.plan_rerun[slug], what, catalog_year=False)
    return None


def has_bare_number(text: str) -> bool:
    """True if `text` (placeholders already removed) still holds a number the engine didn't
    produce."""
    for pattern in (CODE_IN_TEXT, TERM_NAME, CATALOG_YEAR, YEAR):
        text = pattern.sub(" ", text)
    return bool(re.search(r"\d", text) or NUMBER_WORD.search(text))


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_END.split(text.strip()) if s.strip()]


def fill(answer_text: str, stores: Stores) -> list[dict[str, Any]]:
    """`[{text, verified}]`, one per sentence, with every placeholder filled or marked."""
    out = []
    for sentence in split_sentences(answer_text):
        ok = True

        def sub(m: re.Match[str]) -> str:
            nonlocal ok
            value = resolve(m.group(1), stores)
            if value is None:
                ok = False
                return UNAVAILABLE
            return value

        filled = PLACEHOLDER.sub(sub, sentence)
        if has_bare_number(PLACEHOLDER.sub(" ", sentence)):
            ok = False
        out.append({"text": filled, "verified": ok})
    return out
