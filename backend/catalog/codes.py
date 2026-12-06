"""Course codes (docs/spec.md, Course data import → Code lookup)."""

from __future__ import annotations

import json
import re
from functools import lru_cache

from catalog import DATA_DIR

CODE_PATTERN = re.compile(r"^[A-Z][A-Z&\- ]{0,19} [0-9]{1,3}$")
_LETTER_DIGIT = re.compile(r"([A-Z])(\d)")
_ALIAS_CODE = re.compile(r"^(?P<subject>.+) (?P<number>\d+)$")
_SUBJECT = r"[A-Z][A-Z&]*(?: [A-Z][A-Z&]*)*"
_IN_TEXT = re.compile(rf"(?<![A-Za-z-])(?P<subjects>{_SUBJECT}(?:/{_SUBJECT})*) "
                      r"(?P<first>\d{3})(?!\d)|(?<!\d)(?P<next>\d{3})(?!\d)")


@lru_cache
def subjects() -> tuple[dict, ...]:
    return tuple(json.loads((DATA_DIR / "subjects.json").read_text())["subjects"])


@lru_cache
def aliases() -> dict[str, str]:
    """Typed short forms → the subject's `short` name. Never stored as codes."""
    return {a.upper(): s["short"] for s in subjects() for a in s["aliases"]}


def subject_shorts() -> set[str]:
    return {s["short"] for s in subjects()}


def clean_code(text: str) -> str:
    """Upper case, single spaces, trimmed: how stored codes are normalized."""
    return " ".join(text.upper().split())


def _steps_1_2(text: str) -> str:
    return _LETTER_DIGIT.sub(r"\1 \2", clean_code(text))


def _replace_alias(text: str) -> str:
    m = _ALIAS_CODE.match(text)
    if m and m["subject"] in aliases():
        return f"{aliases()[m['subject']]} {m['number']}"
    return text


def normalize_code(text: str) -> str | None:
    """`"cs577"`, `"CS 577"`, `" comp  sci 577 "` → `"COMP SCI 577"`; not a code → None."""
    code = _replace_alias(_steps_1_2(text))
    return code if CODE_PATTERN.match(code) else None


def normalize_query(text: str) -> str:
    """Steps 1–2 always; the alias only if the whole query is an alias or `<alias> <digits>`."""
    q = _steps_1_2(text)
    if q in aliases():
        return aliases()[q]
    return _replace_alias(q)


def split_code(code: str) -> tuple[str, str]:
    """`"COMP SCI 577"` → `("COMP SCI", "577")`."""
    subject, _, number = code.rpartition(" ")
    return subject, number


def codes_in_text(text: str) -> set[str]:
    """The course codes that catalog prose names, with its shorthand written out: `"COMP SCI 367 or
    400"` → both COMP SCI codes, `"STAT/MATH 309"` → STAT 309 and MATH 309 (docs/spec.md, Program
    rules → Courses not in our catalog)."""
    found: set[str] = set()
    subjects_now: list[str] = []
    for m in _IN_TEXT.finditer(text):
        if m["subjects"]:
            subjects_now = m["subjects"].split("/")
        found |= {f"{s} {m['first'] or m['next']}" for s in subjects_now}
    return found


def shorthand_codes(text: str) -> list[tuple[int, int, set[str]]]:
    """Each shorthand number in `text` (the "221" of `"MATH 217 or 221"`) with its span and the
    codes it stands for, read as `codes_in_text` reads them."""
    out: list[tuple[int, int, set[str]]] = []
    subjects_now: list[str] = []
    for m in _IN_TEXT.finditer(text):
        if m["subjects"]:
            subjects_now = m["subjects"].split("/")
        elif subjects_now:
            out.append((m.start("next"), m.end("next"), {f"{s} {m['next']}" for s in subjects_now}))
    return out
