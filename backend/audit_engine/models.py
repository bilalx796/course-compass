"""Engine inputs and outputs (docs/spec.md, Program rules → Engine interface)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from audit_engine.rules import PrereqDocument, ProgramDocument

# Every grade a record entry may hold (docs/spec.md, Grades and credits → Grades).
Grade = Literal["A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P", "T", "U", "N", "W", "I", "NR"]
EntryStatus = Literal["completed", "in_progress", "planned"]
Status = Literal["satisfied", "in_progress", "needs_review", "not_yet"]
NodeKind = Literal["course", "all_of", "n_of", "credits", "from_set", "pool", "manual"]
Flag = Literal["degree_requirements_not_checked", "needs_review", "sharing_disclaimer"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- inputs ---------------------------------------------------------------------------------


class PublishedRules(_Model):
    document: Annotated[ProgramDocument | PrereqDocument, Field(discriminator="kind")]
    version: Annotated[int, Field(ge=1)]


class RecordEntry(_Model):
    course_id: Annotated[str, Field(min_length=1, max_length=40)]
    term: Annotated[str, Field(pattern=r"^\d{4}$")]
    status: EntryStatus
    grade: Grade | None
    credits: Annotated[float, Field(gt=0)]
    at_uw: bool

    @model_validator(mode="after")
    def _grade_matches_status(self) -> RecordEntry:
        if self.status == "completed" and self.grade is None:
            raise ValueError("a completed entry must have a grade")
        if self.status != "completed" and self.grade is not None:
            raise ValueError("an in-progress or planned entry must not have a grade")
        if self.grade == "T" and self.at_uw:
            raise ValueError("a T (transfer, AP or exam) entry cannot be taken at UW–Madison")
        return self


class CourseFacts(_Model):
    course_id: Annotated[str, Field(min_length=1, max_length=40)]
    codes: Annotated[list[str], Field(min_length=1)]  # primary first
    repeatable: bool
    credits_min: Annotated[float, Field(ge=0)]
    credits_max: Annotated[float, Field(ge=0)]
    has_requisites: bool  # requisites_text is not null or empty


# --- outputs --------------------------------------------------------------------------------


class AssignedCourse(_Model):
    course_id: str
    code: str
    term: str
    state: EntryStatus


class NodeResult(_Model):
    id: str
    parent: str | None
    label: str
    status: Status
    unsure: bool
    assigned: list[AssignedCourse]
    missing: list[str]
    kind: NodeKind  # the rule node's type, so a screen can tell a course from a group
    n: int | None = None  # how many children an n_of needs; None for every other kind
    unsure_reason: str | None = None  # why the rule is unclear, as the rules say; None if sure
    code: str | None = None  # a course node's code; None for every other kind
    title: str | None = None  # never set by the engine: GET /api/audit adds the catalog title


class ConstraintResult(_Model):
    id: str
    label: str
    status: Status
    detail: str


class NoteResult(_Model):
    id: str
    text: str
    status: Status


class XOfY(_Model):
    x: int
    y: int


class ProgramAudit(_Model):
    slug: str
    name: str
    catalog_year: str
    status: Status
    eligible: bool
    ineligible_because: list[str]
    requirements: list[NodeResult]
    constraints: list[ConstraintResult]
    notes: list[NoteResult]
    to_declare: list[NodeResult]
    to_declare_status: Status | None
    x_of_y: XOfY
    courses_remaining: int
    flags: list[Flag]


class HiddenProgram(_Model):
    name: str
    because: list[str]


class Discovery(_Model):
    cards: list[ProgramAudit]
    hidden: list[HiddenProgram]


PrereqOutcome = Literal[
    "met", "met_if_planned", "needs_review", "not_met", "none_listed", "not_checked"
]


class PrereqResult(_Model):
    course_id: str
    term: str
    result: PrereqOutcome
    nodes: list[NodeResult]
    note: str


Check = Literal[
    "shape", "tree", "references", "courses", "inactive_course", "quotes", "supported",
    "test_audit",
]


class ValidationError(_Model):
    """One problem with a draft (docs/spec.md, Program rules → Validation)."""

    check: Check
    where: str
    message: str
