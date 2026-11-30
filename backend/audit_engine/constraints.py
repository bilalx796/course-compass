"""GPA and credits constraints (docs/spec.md, Program rules → Constraints and GPA).

Constraints look at all of the student's courses in their set, not only assigned ones, unless the
set uses `"assigned"`. They never consume courses.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from audit_engine.models import CourseFacts, RecordEntry
from audit_engine.record import LETTER_POINTS, Scenario, Unit, grade_counts
from audit_engine.rules import Constraint, CreditsConstraint, GpaConstraint
from audit_engine.sets import Sets
from audit_engine.tree import UnsupportedFeature

GRADE_POINTS = {**LETTER_POINTS, "F": 0.0}


def fmt_credits(x: float) -> str:
    """Credits as the snapshot writes them: `3`, `1.5`."""
    x = round(x, 2)
    return str(int(x)) if x == int(x) else f"{x:g}"


def fmt_gpa(x: float) -> str:
    """Three decimals, truncated, so a GPA below a minimum never displays as the minimum."""
    return f"{math.floor(x * 1000 + 1e-9) / 1000:.3f}"


@dataclass(frozen=True)
class Assigned:
    """The courses assigned to the program's requirements, for sets that use `"assigned"`."""

    course_ids: frozenset[str] = frozenset()
    codes: frozenset[str] = frozenset()

    @classmethod
    def of(cls, units: Collection[Unit]) -> Assigned:
        return cls(
            course_ids=frozenset(u.entry.course_id for u in units),
            codes=frozenset(c for u in units for c in u.codes),
        )

    def has(self, course_id: str, codes: Collection[str]) -> bool:
        return course_id in self.course_ids or any(c in self.codes for c in codes)


@dataclass(frozen=True)
class ConstraintCheck:
    met: bool  # raw, before `unsure`
    detail: str


class Constraints:
    def __init__(self, items: Sequence[Constraint], sets: Sets, letter_grades_only: bool):
        for c in items:
            if not isinstance(c, GpaConstraint | CreditsConstraint):
                raise UnsupportedFeature(f"constraint type {c.type!r} is not supported yet")
        self.items = list(items)
        self.sets = sets
        self.letter_grades_only = letter_grades_only
        self.depends_on_assignment = [sets.uses_assigned(c.set) for c in self.items]

    def check(
        self,
        scenario: Scenario,
        entries: Sequence[RecordEntry],
        units: Sequence[Unit],
        catalog: dict[str, CourseFacts],
        assigned: Assigned,
    ) -> list[ConstraintCheck]:
        return [self._one(c, scenario, entries, units, catalog, assigned) for c in self.items]

    def _in_set(self, set_id: str, course_id: str, codes: Collection[str], a: Assigned) -> bool:
        return self.sets.contains(set_id, codes, assigned=a.has(course_id, codes))

    def _one(self, c, scenario, entries, units, catalog, assigned) -> ConstraintCheck:
        if isinstance(c, GpaConstraint):
            graded_cr, points, pending_cr = 0.0, 0.0, 0.0
            for e in entries:  # every attempt, including repeats
                if c.residence_only and not e.at_uw:
                    continue
                if not self._in_set(c.set, e.course_id, catalog[e.course_id].codes, assigned):
                    continue
                if e.grade in GRADE_POINTS:
                    graded_cr += e.credits
                    points += GRADE_POINTS[e.grade] * e.credits
                elif e.grade is None:  # in progress or planned: toward min_credits only
                    pending_cr += e.credits
            if graded_cr == 0:
                return ConstraintCheck(met=False, detail="no graded courses yet")
            gpa = points / graded_cr
            enough = c.min_credits is None or round(graded_cr + pending_cr, 6) >= c.min_credits
            return ConstraintCheck(
                met=gpa >= c.min_gpa and enough,
                detail=f"GPA {fmt_gpa(gpa)} on {fmt_credits(graded_cr)} credits",
            )
        have = 0.0
        for u in units:  # counted attempts: repeats count once unless repeatable
            if c.residence_only and not u.entry.at_uw:
                continue
            if not self._in_set(c.set, u.entry.course_id, u.codes, assigned):
                continue
            if grade_counts(u.entry.grade, scenario, None, self.letter_grades_only):
                have += u.entry.credits
        have = round(have, 6)
        return ConstraintCheck(
            met=have >= c.min_credits,
            detail=f"{fmt_credits(have)} of {fmt_credits(c.min_credits)} credits",
        )
