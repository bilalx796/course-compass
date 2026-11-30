"""The rule document format (docs/spec.md, Program rules → Program document format).

These Pydantic models check the document's *shape*: fields, patterns, lengths and numeric bounds.
Checks that need the whole document (tree, references, quotes, supported features) belong to
`audit_engine/validate.py`, which is not built yet.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}$")]
Code = Annotated[str, Field(min_length=1, max_length=40)]
Quote = Annotated[str, Field(max_length=500)]
Label = Annotated[str, Field(max_length=120)]
# Grade order for min_grade: A > AB > B > BC > C > D (an F floor would mean "anything").
MinGrade = Literal["A", "AB", "B", "BC", "C", "D"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- program header -------------------------------------------------------------------------


class ProgramInfo(_Strict):
    slug: Annotated[str, Field(pattern=r"^[a-z0-9-]{2,40}$")]
    name: Label
    declared_name: str
    type: Literal["major", "certificate"]
    catalog_year: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")]
    source_url: Annotated[str, Field(max_length=300, pattern=r"^https://guide\.wisc\.edu/")]
    scope_note: Annotated[str, Field(max_length=300)]


class Eligibility(_Strict):
    not_with: list[str] = []


# --- course sets ----------------------------------------------------------------------------


class SetFilter(_Strict):
    subjects: Annotated[list[str], Field(min_length=1)]
    number_min: Annotated[int, Field(ge=1, le=999)] | None = None
    number_max: Annotated[int, Field(ge=1, le=999)] | None = None
    exclude: list[Code] = []

    @model_validator(mode="after")
    def _min_le_max(self) -> SetFilter:
        if (
            self.number_min is not None
            and self.number_max is not None
            and self.number_min > self.number_max
        ):
            raise ValueError("number_min must be ≤ number_max")
        return self


class CourseSet(_Strict):
    id: Id
    label: Label
    source_quote: Quote
    courses: list[Code] | None = None
    filter: SetFilter | None = None
    union: list[str] | None = None

    @model_validator(mode="after")
    def _exactly_one_kind(self) -> CourseSet:
        kinds = [k for k in (self.courses, self.filter, self.union) if k is not None]
        if len(kinds) != 1:
            raise ValueError("a course set has exactly one of courses, filter, union")
        return self


# --- requirement nodes ----------------------------------------------------------------------


class Cap(_Strict):
    set: Id
    max_courses: Annotated[int, Field(ge=1)]


class ShareWith(_Strict):
    node: Id
    courses: list[Code]


class ChildLimit(_Strict):
    child: Id
    min_credits: Annotated[float, Field(gt=0)] | None = None
    max_credits: Annotated[float, Field(gt=0)] | None = None


class _NodeBase(_Strict):
    id: Id
    parent: Id | None
    order: Annotated[int, Field(ge=1)]
    label: Label
    source_quote: Quote
    unsure: bool
    unsure_reason: Annotated[str, Field(max_length=300)] | None
    min_grade: MinGrade | None = None
    caps: list[Cap] | None = None
    share_with: list[ShareWith] | None = None
    totals_once: bool = False

    @model_validator(mode="after")
    def _reason_iff_unsure(self) -> _NodeBase:
        if self.unsure and not self.unsure_reason:
            raise ValueError("unsure_reason is required when unsure is true")
        if not self.unsure and self.unsure_reason is not None:
            raise ValueError("unsure_reason must be null when unsure is false")
        return self


class CourseNode(_NodeBase):
    type: Literal["course"]
    code: Code
    allow_concurrent: bool = False  # prerequisite documents only


class AllOfNode(_NodeBase):
    type: Literal["all_of"]


class NOfNode(_NodeBase):
    type: Literal["n_of"]
    n: Annotated[int, Field(ge=1)]


class CreditsNode(_NodeBase):
    type: Literal["credits"]
    min_credits: Annotated[float, Field(gt=0)]
    min_courses: Annotated[int, Field(ge=1)] | None = None
    child_limits: list[ChildLimit] = []


class FromSetNode(_NodeBase):
    type: Literal["from_set"]
    set: Id
    min_courses: Annotated[int, Field(ge=1)] | None = None
    min_credits: Annotated[float, Field(gt=0)] | None = None


class PoolNode(_NodeBase):
    type: Literal["pool"]
    set: Id


class ManualNode(_NodeBase):
    type: Literal["manual"]
    text: Annotated[str, Field(max_length=500)]
    assume_unmet: bool = False  # prerequisite documents only


Node = Annotated[
    CourseNode | AllOfNode | NOfNode | CreditsNode | FromSetNode | PoolNode | ManualNode,
    Field(discriminator="type"),
]


# --- constraints and notes ------------------------------------------------------------------


class _ConstraintBase(_Strict):
    id: Id
    label: Label
    source_quote: Quote
    unsure: bool
    unsure_reason: Annotated[str, Field(max_length=300)] | None


class GpaConstraint(_ConstraintBase):
    type: Literal["gpa"]
    set: Id
    min_gpa: Annotated[float, Field(ge=0, le=4)]
    residence_only: bool
    min_credits: Annotated[float, Field(gt=0)] | None = None


class CreditsConstraint(_ConstraintBase):
    type: Literal["credits"]
    set: Id
    min_credits: Annotated[float, Field(gt=0)]
    residence_only: bool


class TotalsConstraint(_ConstraintBase):
    type: Literal["totals"]
    min_courses: Annotated[int, Field(ge=1)] | None = None
    min_credits: Annotated[float, Field(gt=0)] | None = None
    set: Id | None = None


Constraint = Annotated[
    GpaConstraint | CreditsConstraint | TotalsConstraint, Field(discriminator="type")
]


class Note(_Strict):
    id: Id
    text: Annotated[str, Field(max_length=500)]
    source_quote: Quote


# --- documents ------------------------------------------------------------------------------


class ProgramDocument(_Strict):
    schema_version: Literal[1]
    kind: Literal["program"]
    program: ProgramInfo
    eligibility: Eligibility
    letter_grades_only: bool
    max_shared_credits: float | None  # must be null in schema_version 1 (validate.py)
    count_repeats_once: list[Code] = []
    course_sets: list[CourseSet] = []
    requirements: Annotated[list[Node], Field(min_length=1)]
    to_declare: list[Node] = []
    constraints: list[Constraint] = []
    notes: list[Note] = []


class PrereqDocument(_Strict):
    schema_version: Literal[1]
    kind: Literal["prereq"]
    course: Code
    nodes: Annotated[list[Node], Field(min_length=1)]
