"""From a student's record to the courses that count in one scenario.

docs/spec.md, Program rules → Grades and credits (grades, repeats) and Statuses (scenarios C, P, R).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from audit_engine.models import CourseFacts, RecordEntry

Scenario = Literal["C", "P", "R"]
SCENARIOS: tuple[Scenario, ...] = ("C", "P", "R")

LETTER_POINTS: dict[str, float] = {"A": 4.0, "AB": 3.5, "B": 3.0, "BC": 2.5, "C": 2.0, "D": 1.0}
NON_LETTER_PASS = frozenset({"S", "CR", "P", "T"})
UNKNOWN = frozenset({"I", "NR"})


def stricter_grade(a: str | None, b: str | None) -> str | None:
    """The higher of two `min_grade` floors (A > AB > … > D); None means no floor."""
    if a is None:
        return b
    if b is None:
        return a
    return a if LETTER_POINTS[a] >= LETTER_POINTS[b] else b


def grade_counts(
    grade: str | None, scenario: Scenario, min_grade: str | None, letter_grades_only: bool
) -> bool:
    """Whether an attempt with this grade counts toward a requirement in this scenario."""
    if grade is None:  # in progress or planned: only present in P and R; assumed to meet min_grade
        return scenario != "C"
    if grade in UNKNOWN:  # I, NR: not met in C and P, met in R
        return scenario == "R"
    if grade in LETTER_POINTS:
        return min_grade is None or LETTER_POINTS[grade] >= LETTER_POINTS[min_grade]
    if grade in NON_LETTER_PASS:
        return not letter_grades_only and min_grade is None
    return False  # F, U, N, W


@dataclass(frozen=True)
class Unit:
    """One counted attempt: the course it is, and the record entry that counts."""

    entry: RecordEntry
    codes: tuple[str, ...]

    @property
    def primary_code(self) -> str:
        return self.codes[0]

    def sort_key(self) -> tuple[str, str, str]:
        return (self.primary_code, self.entry.term, self.entry.course_id)


def _rank(entry: RecordEntry) -> tuple[int, float, int]:
    """Smaller is better (docs/spec.md, Repeated courses); ties go to the latest term."""
    g = entry.grade
    if g in LETTER_POINTS:
        rank, quality = 0, -LETTER_POINTS[g]
    elif g in NON_LETTER_PASS:
        rank, quality = 1, 0.0
    elif g is None:
        rank, quality = 2, 0.0
    else:
        rank, quality = 3, 0.0
    return (rank, quality, -int(entry.term))


def _groups(entries: list[RecordEntry], catalog: dict[str, CourseFacts]) -> list[list[int]]:
    """Attempts of the same course: same course_id or any shared code (union–find)."""
    parent = list(range(len(entries)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first_by_key: dict[str, int] = {}
    for i, e in enumerate(entries):
        for key in [f"id:{e.course_id}", *(f"code:{c}" for c in catalog[e.course_id].codes)]:
            j = first_by_key.setdefault(key, i)
            parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(entries)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def counted_units(
    record: Iterable[RecordEntry],
    catalog: dict[str, CourseFacts],
    scenario: Scenario,
    count_repeats_once: Iterable[str] = (),
) -> list[Unit]:
    """The attempts that count in `scenario`, sorted by primary code, then term."""
    entries = [e for e in record if scenario != "C" or e.status == "completed"]
    for e in entries:
        if e.course_id not in catalog:
            raise ValueError(f"no CourseFacts for course_id {e.course_id!r}")
    once = set(count_repeats_once)
    units: list[Unit] = []
    for group in _groups(entries, catalog):
        facts = [catalog[entries[i].course_id] for i in group]
        repeatable = all(f.repeatable for f in facts) and not any(
            c in once for f in facts for c in f.codes
        )
        chosen = group if repeatable else [min(group, key=lambda i: _rank(entries[i]))]
        units.extend(
            Unit(entry=entries[i], codes=tuple(catalog[entries[i].course_id].codes))
            for i in chosen
        )
    return sorted(units, key=Unit.sort_key)
