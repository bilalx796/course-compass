"""Bodies for auth and profile (docs/spec.md, API → Auth and profile)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(_In):
    # Lengths are checked in code so the messages match the spec; these caps only bound the input.
    username: Annotated[str, Field(max_length=200)]
    password: Annotated[str, Field(max_length=1000)]


class DeclaredProgramsIn(_In):
    names: Annotated[list[str], Field(max_length=10)]


class Me(BaseModel):
    id: int
    username: str
    role: Literal["student", "admin"]
    declared_programs: list[str]
    is_demo: bool


class DemoAccount(BaseModel):
    username: str


class DemoAccounts(BaseModel):
    password: str | None  # null only before the seed file exists
    accounts: list[DemoAccount]


class ProgramName(BaseModel):
    name: str
    slug: str | None  # the published document whose declared_name this is, if any
