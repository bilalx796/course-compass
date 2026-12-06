"""Bodies for the record, engine and plan endpoints (docs/spec.md, API → Record, Engine, Plans)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Grade = Literal["A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P", "T", "U", "N", "W", "I", "NR"]
Term = Annotated[str, Field(min_length=1, max_length=8)]
CourseId = Annotated[str, Field(min_length=1, max_length=40)]
Credits = Annotated[float, Field(gt=0, le=99.9)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecordIn(_In):
    course_id: CourseId
    term: Term
    status: Literal["completed", "in_progress"]
    grade: Grade | None = None
    credits: Credits
    at_uw: bool = True


class RecordPatch(_In):
    course_id: CourseId | None = None
    term: Term | None = None
    status: Literal["completed", "in_progress"] | None = None
    grade: Grade | None = None
    credits: Credits | None = None
    at_uw: bool | None = None


class ParseIn(_In):
    text: Annotated[str, Field(min_length=1, max_length=20000)]


class ParsedCourse(BaseModel):
    code: str
    course_id: str
    title: str
    credits_min: float
    credits_max: float
    active: bool
    grade: str | None
    in_record: bool


class ParseOut(BaseModel):
    courses: list[ParsedCourse]
    unknown: list[str]
    truncated: bool


class RecordBatchIn(_In):
    entries: Annotated[list[RecordIn], Field(min_length=1, max_length=60)]


class RecordOut(BaseModel):
    id: int
    course_id: str
    code: str
    title: str
    term: str
    term_name: str
    status: str
    grade: str | None
    credits: float
    at_uw: bool


class RecordBatchOut(BaseModel):
    entries: list[RecordOut]


class CreditsEntered(BaseModel):
    completed: float
    in_progress: float


class RecordList(BaseModel):
    entries: list[RecordOut]
    credits_entered: CreditsEntered


class ProgramSummary(BaseModel):
    slug: str
    name: str
    type: str
    catalog_year: str
    declared_name: str
    source_url: str


class PlanEntryIn(_In):
    course_id: CourseId
    term: Term
    credits: Credits


class PlanIn(_In):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    programs: Annotated[list[str], Field(max_length=10)] = []
    entries: Annotated[list[PlanEntryIn], Field(max_length=100)] = []
    from_advisor_run_id: int | None = None


class ProjectIn(_In):
    programs: Annotated[list[str], Field(max_length=10)] = []
    entries: Annotated[list[PlanEntryIn], Field(max_length=100)] = []


class Candidate(_In):
    course_id: CourseId
    term: Term


class WouldCountIn(ProjectIn):
    candidates: Annotated[list[Candidate], Field(min_length=1, max_length=10)]


class PlanSummary(BaseModel):
    id: int
    name: str
    programs: list[str]
    from_advisor_run_id: int | None
    updated_at: str
    term_count: int
    course_count: int


class PlanEntryOut(BaseModel):
    course_id: str
    code: str
    title: str
    term: str
    credits: float
    started: bool  # "This term has started — move these courses to your record."


class PlanOut(BaseModel):
    id: int
    name: str
    programs: list[str]
    from_advisor_run_id: int | None
    created_at: str
    updated_at: str
    entries: list[PlanEntryOut]
