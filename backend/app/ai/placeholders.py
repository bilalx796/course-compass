"""Placeholders and the bare-number check (docs/spec.md, AI pipeline → Checking the answer, step 1).

The model writes numbers only as placeholders; code fills them from engine results in the
`RunContext`. A sentence is **unverified** if a placeholder can't be filled, or if a digit or a
number word from *two* to *twenty* is left once course codes, term names, catalog years and years
are removed, or if it says prerequisites are met and the engine didn't find that in this run.

Sentences about a plan that wasn't kept are removed, and our internal ids never reach the student.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.ai.claims import claimed_codes, conditional_codes
from audit_engine.models import ProgramAudit
from catalog.codes import CODE_PATTERN, shorthand_codes

UNAVAILABLE = "[unavailable]"
# The words of the frontend's status badges (Restyle), so an answer matches the audit page.
STATUS_LABEL = {"satisfied": "Satisfied", "in_progress": "In Progress",
                "needs_review": "Needs Review", "not_yet": "Not Yet"}

PREREQS_OK = {"met", "none_listed"}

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
LIST_MARKER = re.compile(r"^[ \t]*\d{1,2}[.)][ \t]+", re.MULTILINE)


@dataclass(frozen=True)
class Stores:
    audits: dict[str, ProgramAudit]
    plan_rerun: dict[str, ProgramAudit]
    plan_terms: int | None  # terms in the kept draft plan; None if no plan was kept
    plan_credits: dict[str, float]  # term code → planned credits
    prereqs: dict[str, set[str]] = field(default_factory=dict)  # course code → engine results
    on_record: frozenset[str] = frozenset()  # every code of the courses on the student's record
    # every code named in the prerequisite text of a course checked in this run
    catalog_codes: frozenset[str] = frozenset()

    def names(self) -> dict[str, str]:
        """Internal ids → what the student should read. Real audits win over the plan re-run, and
        the first audit wins if two programs share an id."""
        out: dict[str, str] = {}
        for a in [*self.audits.values(), *self.plan_rerun.values()]:
            out.setdefault(a.slug, a.name)
            for node in [*a.requirements, *a.to_declare, *a.constraints]:
                out.setdefault(node.id, node.label)
        return out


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
    for node in [*a.requirements, *a.to_declare, *a.constraints]:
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


def without_catalog_shorthand(text: str, catalog_codes: frozenset[str]) -> str:
    """`text` with each shorthand number that stands for one of `catalog_codes` (codes named in
    the prerequisite text of a course checked in this run) removed: it quotes the catalog. Run it
    on the original text, before labels are blanked: a label such as "MATH 341" carries the
    subject of the "345" after it."""
    for start, end, codes in reversed(shorthand_codes(text)):
        if codes & catalog_codes:
            text = text[:start] + " " + text[end:]
    return text


def has_bare_number(text: str, catalog_codes: frozenset[str] = frozenset()) -> bool:
    """True if `text` (placeholders already removed) still holds a number the engine didn't
    produce. Catalog shorthand doesn't count (`without_catalog_shorthand`)."""
    text = without_catalog_shorthand(text, catalog_codes)
    for pattern in (CODE_IN_TEXT, TERM_NAME, CATALOG_YEAR, YEAR):
        text = pattern.sub(" ", text)
    return bool(re.search(r"\d", text) or NUMBER_WORD.search(text))


def split_sentences(text: str) -> list[str]:
    text = LIST_MARKER.sub("", text.strip())
    return [s.strip() for s in SENTENCE_END.split(text) if s.strip()]


class InternalNames:
    """Finds our ids in the model's prose: one alone in parentheses goes, and one that can't be an
    ordinary word (it has `_`, `-` or a digit) becomes its label."""

    def __init__(self, names: dict[str, str]):
        self.names = names
        self.in_parens = self._pattern(names, r"\s*\((?:{})\)")
        self.bare = self._pattern([n for n in names if re.search(r"[_\-\d]", n)],
                                  r"(?<![\w-])(?:{})(?![\w-])")
        self.labels = self._pattern(set(names.values()), r"(?<!\w)(?:{})(?!\w)")

    @staticmethod
    def _pattern(ids: Iterable[str], template: str) -> re.Pattern[str] | None:
        longest_first = sorted(ids, key=len, reverse=True)
        return re.compile(template.replace("{}", "|".join(map(re.escape, longest_first)))) \
            if longest_first else None

    def replace(self, text: str, *, show: bool) -> str:
        """`show`: with the labels, for the student; else with blanks, for the number check."""
        if self.labels and not show:  # "39 total credits in the major" is the engine's own name
            text = self.labels.sub(" ", text)
        if self.in_parens:
            text = self.in_parens.sub("", text)
        if self.bare:
            text = self.bare.sub(lambda m: self.names[m.group(0)] if show else " ", text)
        return text


def unsupported_claim(text: str, s: Stores) -> bool:
    """Whether the sentence says prerequisites are met without the engine's result for it."""
    targets = claimed_codes(text)
    if not targets:
        return False
    named = set(CODE_IN_TEXT.findall(text)) - s.on_record
    if all(t is not None for t in targets):
        # The courses the claim names always count; another course doesn't when the catalog's
        # prerequisite text names it or it sits in a conditional part.
        claimed = {code for t in targets for code in t or []} - s.on_record
        named = claimed | (named - claimed - s.catalog_codes - conditional_codes(text))
    results = [s.prereqs.get(code, set()) for code in named] if named else [
        set().union(*s.prereqs.values())]
    return not all(r and r <= PREREQS_OK for r in results)


def fill(answer_text: str, stores: Stores) -> list[dict[str, Any]]:
    """`[{text, verified}]`, one per sentence, with every placeholder filled or marked. Without a
    kept plan, sentences that use a `plan:` placeholder are left out."""
    ids = InternalNames(stores.names())
    out = []
    for sentence in split_sentences(answer_text):
        pieces = PLACEHOLDER.split(sentence)  # prose, placeholder, prose, …
        prose, inner = pieces[::2], pieces[1::2]
        if stores.plan_terms is None and any(p.strip().startswith("plan:") for p in inner):
            continue
        values = [resolve(p, stores) for p in inner]
        shown = [ids.replace(p, show=True) for p in prose]
        text = shown[0] + "".join((UNAVAILABLE if v is None else v) + p
                                  for v, p in zip(values, shown[1:], strict=True))
        scanned = " ".join(ids.replace(without_catalog_shorthand(p, stores.catalog_codes),
                                       show=False) for p in prose)
        out.append({"text": text.strip(),
                    "verified": None not in values
                    and not has_bare_number(scanned, stores.catalog_codes)
                    and not unsupported_claim(text, stores)})
    return out
