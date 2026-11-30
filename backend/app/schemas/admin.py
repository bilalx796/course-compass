"""Bodies for the admin rule and import endpoints (docs/spec.md, API → Admin)."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImportIn(_In):
    kind: Literal["program", "prereq"]
    program_form: dict[str, Any] | None = None  # program imports
    course_id: Annotated[str, Field(max_length=40)] | None = None  # prerequisite imports
    source_text: Annotated[str, Field(max_length=200_000)] | None = None  # programs only


class BatchIn(_In):
    program_slug: Annotated[str, Field(max_length=40)]


class DraftIn(_In):
    """A hand-written draft ("Write rules by hand")."""

    kind: Literal["program", "prereq"]
    program_form: dict[str, Any] | None = None
    course_id: Annotated[str, Field(max_length=40)] | None = None
    source_text: Annotated[str, Field(max_length=200_000)]
    from_version_id: int | None = None


class DraftEdit(_In):
    document: Any
    source_text: Annotated[str, Field(max_length=200_000)]


class ApproveIn(_In):
    acknowledged_warnings: list[str] = []
