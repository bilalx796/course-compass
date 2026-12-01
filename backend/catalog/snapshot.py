"""`snapshot.json` and `manual_courses.json` (docs/spec.md, Course data import → Snapshot format,
Snapshot validation). One model, used by `fetch` before writing and by `load` before reading.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from catalog.codes import CODE_PATTERN
from catalog.terms import is_term

CAPS = {"title": 200, "description": 4000, "requisites_text": 2000, "typically_offered": 100}
_ENROLL_ID = re.compile(r"^\d{6}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Attribute(_Strict):
    code: str
    label: str


class CodeRow(_Strict):
    code: Annotated[str, Field(pattern=CODE_PATTERN.pattern)]
    subject_short: Annotated[str, Field(min_length=1, max_length=20)]
    catalog_number: Annotated[str, Field(pattern=r"^\d{1,3}$")]
    is_primary: bool


def _one_decimal(x: float) -> bool:
    return abs(round(x * 10) - x * 10) < 1e-9


class Course(_Strict):
    course_id: Annotated[str, Field(min_length=1, max_length=40)]
    codes: Annotated[list[CodeRow], Field(min_length=1)]
    title: Annotated[str, Field(min_length=1, max_length=CAPS["title"])]
    credits_min: float
    credits_max: float
    description: Annotated[str, Field(max_length=CAPS["description"])] | None = None
    requisites_text: Annotated[str, Field(max_length=CAPS["requisites_text"])] | None = None
    typically_offered: Annotated[str, Field(max_length=CAPS["typically_offered"])] | None = None
    breadths: list[Attribute] = []
    level: Attribute | None = None
    gen_ed: Attribute | None = None
    ls_credit: Attribute | None = None
    repeatable: bool = False
    last_taught_term: str | None = None
    source_term: str | None = None
    active: bool = True
    fetched_at: str | None = None

    @field_validator("credits_min", "credits_max", mode="before")
    @classmethod
    def _number(cls, v: Any) -> Any:
        if isinstance(v, bool) or not isinstance(v, int | float):
            raise ValueError("credits must be a JSON number")
        return v

    @field_validator("last_taught_term", "source_term")
    @classmethod
    def _term(cls, v: str | None) -> str | None:
        if v is not None and not is_term(v):
            raise ValueError(f"not a term code: {v!r}")
        return v

    @model_validator(mode="after")
    def _course_rules(self) -> Course:
        for name in ("credits_min", "credits_max"):
            value = getattr(self, name)
            if isinstance(value, bool) or not _one_decimal(value):
                raise ValueError(f"{name} must have at most one decimal place")
        if not 0 <= self.credits_min <= self.credits_max <= 99.9 or self.credits_max <= 0:
            raise ValueError("credits must satisfy 0 ≤ min ≤ max ≤ 99.9 and max > 0")
        if sum(c.is_primary for c in self.codes) != 1:
            raise ValueError("a course has exactly one primary code")
        return self

    @property
    def primary(self) -> str:
        return next(c.code for c in self.codes if c.is_primary)


Source = Literal["enroll", "guide", "manual"]


class Snapshot(_Strict):
    schema_version: Literal[1]
    source: Source
    fetched_at: str | None
    subjects: dict[str, str]
    courses: list[Course]

    @model_validator(mode="after")
    def _file_rules(self) -> Snapshot:
        ids = [c.course_id for c in self.courses]
        if len(ids) != len(set(ids)):
            raise ValueError("course_id values must be unique")
        for c in self.courses:
            if self.source == "enroll" and not _ENROLL_ID.match(c.course_id):
                raise ValueError(f"{c.course_id!r}: enroll course_ids are 6 digits")
            if self.source in ("guide", "manual") and c.course_id != f"{self.source}:{c.primary}":
                raise ValueError(f"{c.course_id!r}: a {self.source} course_id is "
                                 f"'{self.source}:<primary code>'")
        owner: dict[str, str] = {}
        for c in self.courses:
            if not c.active:
                continue
            for code in c.codes:
                if code.code in owner:
                    raise ValueError(f"{code.code} belongs to two active courses: "
                                     f"{owner[code.code]} and {c.course_id}")
                owner[code.code] = c.course_id
        return self


def empty_snapshot(source: Source = "enroll") -> Snapshot:
    return Snapshot(schema_version=1, source=source, fetched_at=None, subjects={}, courses=[])


def read_snapshot(path: Path, source: Source | tuple[Source, ...]) -> Snapshot:
    """`source` is the one allowed value, or several (snapshot.json may be enroll or guide)."""
    allowed = (source,) if isinstance(source, str) else source
    snap = Snapshot.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if snap.source not in allowed:
        raise ValueError(f"{path.name}: source must be one of {allowed}")
    return snap


def _credits(x: float) -> int | float:
    return int(x) if float(x).is_integer() else round(x, 1)


def to_json(snap: Snapshot) -> str:
    """Stable text: courses by course_id, codes by code, keys in the spec's order, whole credits
    as integers, two-space indent and one trailing newline. MR diffs show only real changes."""
    courses: list[dict[str, Any]] = []
    for c in sorted(snap.courses, key=lambda c: c.course_id):
        d = c.model_dump()
        d["codes"] = sorted(d["codes"], key=lambda x: x["code"])
        d["credits_min"], d["credits_max"] = _credits(c.credits_min), _credits(c.credits_max)
        courses.append(d)
    doc = {"schema_version": snap.schema_version, "source": snap.source,
           "fetched_at": snap.fetched_at, "subjects": dict(sorted(snap.subjects.items())),
           "courses": courses}
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def write_snapshot(path: Path, snap: Snapshot) -> None:
    Snapshot.model_validate(snap.model_dump())  # never write a file `load` would refuse
    path.write_text(to_json(snap), encoding="utf-8")
