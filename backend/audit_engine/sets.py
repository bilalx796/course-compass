"""Course sets: which courses a set contains (docs/spec.md, Program rules → Course sets)."""

from __future__ import annotations

from collections.abc import Collection, Iterable

from audit_engine.rules import CourseSet

ASSIGNED = "assigned"


def split_code(code: str) -> tuple[str, int] | None:
    """`"COMP SCI 577"` → `("COMP SCI", 577)`; the number is compared as an integer."""
    subject, _, number = code.rpartition(" ")
    return (subject, int(number)) if subject and number.isdigit() else None


class Sets:
    def __init__(self, course_sets: Iterable[CourseSet]):
        self.by_id = {s.id: s for s in course_sets}

    def uses_assigned(self, set_id: str, _seen: frozenset[str] = frozenset()) -> bool:
        if set_id == ASSIGNED:
            return True
        if set_id in _seen:
            raise ValueError(f"course set {set_id!r} is part of a union cycle")
        s = self._get(set_id)
        return any(self.uses_assigned(m, _seen | {set_id}) for m in s.union or [])

    def label(self, set_id: str) -> str:
        return self._get(set_id).label

    def contains(
        self, set_id: str, codes: Collection[str], assigned: bool = False,
        _seen: frozenset[str] = frozenset(),
    ) -> bool:
        """Whether a course with these codes is in the set. `assigned`: the course is assigned to
        this program's requirements (only for sets that use `"assigned"`)."""
        if set_id == ASSIGNED:
            return assigned
        if set_id in _seen:
            raise ValueError(f"course set {set_id!r} is part of a union cycle")
        s = self._get(set_id)
        if s.courses is not None:
            return any(c in codes for c in s.courses)
        if s.filter is not None:
            f = s.filter
            if any(c in f.exclude for c in codes):
                return False
            for code in codes:
                parts = split_code(code)
                if parts is None or parts[0] not in f.subjects:
                    continue
                n = parts[1]
                if (f.number_min is None or n >= f.number_min) and (
                    f.number_max is None or n <= f.number_max
                ):
                    return True
            return False
        return any(
            self.contains(m, codes, assigned, _seen | {set_id}) for m in s.union or []
        )

    def _get(self, set_id: str) -> CourseSet:
        if set_id not in self.by_id:
            raise ValueError(f"unknown course set {set_id!r}")
        return self.by_id[set_id]
