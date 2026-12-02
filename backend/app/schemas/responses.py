"""Response models for routes that build their JSON by hand (docs/spec.md, API → Conventions:
response models). They are declared in each route's `responses=` for the OpenAPI document, so the
frontend can generate types; routes still return their JSON unchanged. `tests/api/
test_openapi_contract.py` validates real responses against them, and every model forbids extra
keys, so the documented shape can't drift from the real one."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from audit_engine.models import PrereqResult, ProgramAudit, Status
from audit_engine.models import ValidationError as EngineValidationError


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Health(_Out):
    status: Literal["ok"]


# --- courses --------------------------------------------------------------------------------


class CourseHit(_Out):
    course_id: str
    code: str
    title: str
    credits: str
    credits_min: float
    credits_max: float
    typically_offered: str | None
    active: bool
    last_taught: str | None


class Attribute(_Out):
    code: str
    label: str


class CourseDetail(_Out):
    course_id: str
    code: str
    all_codes: list[str]
    title: str
    credits: str
    credits_min: float
    credits_max: float
    description: str | None
    requisites_text: str | None
    requisites_note: str
    typically_offered: str | None
    breadths: list[Attribute]
    level: Attribute | None
    last_taught: str | None
    active: bool
    note: str | None = None


# --- planner --------------------------------------------------------------------------------


class ProjectionPrereq(_Out):
    course_id: str
    term: str
    result: PrereqResult


class Projection(_Out):
    audits: list[ProgramAudit]
    prereqs: list[ProjectionPrereq]
    credits_by_term: dict[str, float]
    started_terms: list[str]


class CountsToward(_Out):
    slug: str
    requirement_id: str
    label: str


class WouldCountResult(_Out):
    """With `problem` set, `counts_toward` is empty and `prereq` is null."""

    course_id: str
    problem: str | None
    counts_toward: list[CountsToward]
    prereq: PrereqResult | None


class WouldCount(_Out):
    results: list[WouldCountResult]


# --- advisor --------------------------------------------------------------------------------


class Sentence(_Out):
    text: str
    verified: bool


class AdvisorCitation(_Out):
    program_slug: str
    program_name: str
    requirement_id: str
    label: str
    status: Status


class PlanCourse(_Out):
    course_id: str
    code: str
    credits: float
    prereq: str
    prereq_note: str
    warning: bool


class PlanTerm(_Out):
    term: str
    term_name: str
    courses: list[PlanCourse]


class PlanProgram(_Out):
    slug: str
    name: str
    x: int
    y: int
    courses_remaining: int
    status: Status


class PlanCard(_Out):
    terms: list[PlanTerm]
    programs: list[PlanProgram]
    draft_programs: list[str]
    credits_by_term: dict[str, float]


class AdvisorAnswer(_Out):
    run_id: int
    status: Literal["answered", "incomplete", "unavailable"]
    sentences: list[Sentence]
    citations: list[AdvisorCitation]
    plan: PlanCard | None
    plan_dropped_reason: str | None
    steps: list[str]
    catalog_years: dict[str, str]


# --- admin ----------------------------------------------------------------------------------


class VersionSummary(_Out):
    id: int
    kind: Literal["program", "prereq"]
    program_slug: str | None
    course_id: str | None
    version: int
    status: Literal["draft", "published", "superseded", "discarded"]
    created_at: str
    created_by: int | None
    approved_by: int | None
    approved_at: str | None
    created_from_import_id: int | None


class DraftRow(_Out):
    id: int
    version: int
    created_at: str
    error_count: int


class AdminProgram(_Out):
    slug: str
    name: str
    type: Literal["major", "certificate"] | None
    published_version: int | None
    drafts: list[DraftRow]


class ImportRow(_Out):
    id: int
    kind: Literal["program", "prereq"]
    program_slug: str | None
    course_id: str | None
    program_form: dict[str, Any] | None
    batch_id: str | None
    status: Literal["queued", "running", "succeeded", "failed"]
    model_id: str
    prompt_version: str
    raw_outputs: list[Any] | None
    instruction_flags: list[Any] | None
    error: str | None
    draft_version_id: int | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    created_at: str
    finished_at: str | None


class ImportStarted(_Out):
    id: int


class BatchStarted(_Out):
    batch_id: str
    count: int


class Validation(_Out):
    errors: list[EngineValidationError]
    unsure: list[dict[str, Any]]
    warnings: list[dict[str, Any]]


class DemoAudit(_Out):
    username: str
    status: Status | None = None
    x_of_y: dict[str, int] | None = None
    error: str | None = None


class Span(_Out):
    start: int
    end: int


class QuoteSpan(Span):
    id: str


class Highlights(_Out):
    """Offsets into `source`, the normalized source text (Frontend structure → Step 7b)."""
    source: str
    flags: list[Span]
    quotes: list[QuoteSpan]


class VersionDetail(_Out):
    row: VersionSummary
    document: dict[str, Any]
    source_text: str
    validation: Validation
    test_audit: dict[str, Any] | None
    demo_audits: list[DemoAudit]
    import_: ImportRow | None = None
    highlights: Highlights

    model_config = ConfigDict(extra="forbid", populate_by_name=True,
                              alias_generator=lambda name: "import" if name == "import_"
                              else name)


class ExportFile(_Out):
    format: Literal[1]
    content_hash: str
    document: dict[str, Any]
    source_text: str


def ok(model: Any, status: int = 200) -> dict[int | str, dict[str, Any]]:
    """`responses=` for a route that returns its JSON by hand."""
    return {status: {"model": model}}
