"""ORM models for the 11 tables (docs/spec.md, Data model).

The migration in `alembic/versions/` creates exactly these; `tests/test_migrations.py` checks that
the two agree. Column notes point at the spec section that defines each table.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    JSON,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

GRADES = ("A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P", "T", "U", "N", "W", "I", "NR")
TABLE_ARGS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"}

Credits = Numeric(3, 1)
TermCode = CHAR(4)
CourseId = String(40)
Json = JSON()


class Base(DeclarativeBase):
    pass


# --- Users and sessions (Data model → Users and sessions) -----------------------------------


class User(Base):
    __tablename__ = "users"
    __table_args__ = TABLE_ARGS

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(Enum("student", "admin", name="role"), nullable=False)
    declared_programs: Mapped[list[str]] = mapped_column(
        Json, nullable=False, server_default=text("(JSON_ARRAY())")
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = TABLE_ARGS

    token_hash: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


# --- Courses (Course data import → Tables) --------------------------------------------------


class Course(Base):
    __tablename__ = "courses"
    __table_args__ = TABLE_ARGS

    course_id: Mapped[str] = mapped_column(CourseId, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    credits_min: Mapped[Decimal] = mapped_column(Credits, nullable=False)
    credits_max: Mapped[Decimal] = mapped_column(Credits, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    requisites_text: Mapped[str | None] = mapped_column(Text)  # never evaluated
    typically_offered: Mapped[str | None] = mapped_column(String(100))
    breadths: Mapped[list[Any]] = mapped_column(Json, nullable=False)
    level: Mapped[dict | None] = mapped_column(Json)
    gen_ed: Mapped[dict | None] = mapped_column(Json)
    ls_credit: Mapped[dict | None] = mapped_column(Json)
    repeatable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    last_taught_term: Mapped[str | None] = mapped_column(TermCode)
    source_term: Mapped[str | None] = mapped_column(TermCode)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    source: Mapped[str] = mapped_column(
        Enum("enroll", "guide", "manual", name="course_source"), nullable=False
    )
    imported_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class CourseCode(Base):
    __tablename__ = "course_codes"
    __table_args__ = (Index("ix_course_codes_code", "code"), TABLE_ARGS)

    course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(24), primary_key=True)
    subject_short: Mapped[str] = mapped_column(String(20), nullable=False)
    catalog_number: Mapped[str] = mapped_column(String(3), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False)


# --- Program rules (Program rules → Lifecycle and storage; AI pipeline → AI tables) ---------

_ONE_OWNER = (
    "(kind = 'program' AND program_slug IS NOT NULL AND course_id IS NULL) OR "
    "(kind = 'prereq' AND course_id IS NOT NULL AND program_slug IS NULL)"
)


class Program(Base):
    __tablename__ = "programs"
    __table_args__ = TABLE_ARGS

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[str] = mapped_column(
        Enum("major", "certificate", name="program_type"), nullable=False
    )
    catalog_year: Mapped[str] = mapped_column(CHAR(7), nullable=False)
    source_url: Mapped[str] = mapped_column(String(300), nullable=False)
    # The FK is added after rule_versions exists (Data model → Deletes and migrations).
    published_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("rule_versions.id", name="fk_programs_published_version", use_alter=True)
    )


class RuleImport(Base):
    __tablename__ = "rule_imports"
    __table_args__ = (
        CheckConstraint(_ONE_OWNER, name="ck_rule_imports_one_owner"),
        Index("ix_rule_imports_status", "status"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(Enum("program", "prereq", name="rule_kind"), nullable=False)
    program_slug: Mapped[str | None] = mapped_column(String(40))
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.course_id", ondelete="RESTRICT", onupdate="RESTRICT")
    )
    program_form: Mapped[dict | None] = mapped_column(Json)
    batch_id: Mapped[str | None] = mapped_column(CHAR(36))
    source_text: Mapped[str] = mapped_column(Text().with_variant(MEDIUMTEXT(), "mysql"),
                                             nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("queued", "running", "succeeded", "failed", name="import_status"), nullable=False
    )
    model_id: Mapped[str] = mapped_column(String(60), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(60), nullable=False)
    raw_outputs: Mapped[list[str] | None] = mapped_column(Json)
    instruction_flags: Mapped[list[Any] | None] = mapped_column(Json)
    error: Mapped[str | None] = mapped_column(String(500))
    # The FK is added after rule_versions exists (AI pipeline → AI tables).
    draft_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("rule_versions.id", name="fk_rule_imports_draft_version", use_alter=True)
    )
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class RuleVersion(Base):
    __tablename__ = "rule_versions"
    __table_args__ = (
        CheckConstraint(_ONE_OWNER, name="ck_rule_versions_one_owner"),
        UniqueConstraint("program_slug", "version", name="uq_rule_versions_program_version"),
        UniqueConstraint("course_id", "version", name="uq_rule_versions_course_version"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(Enum("program", "prereq", name="rule_kind"), nullable=False)
    program_slug: Mapped[str | None] = mapped_column(String(40))
    # RESTRICT is required: MySQL refuses CHECK constraints and generated columns over a column
    # whose FK uses CASCADE or SET NULL (Program rules → Lifecycle and storage).
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.course_id", ondelete="RESTRICT", onupdate="RESTRICT")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("draft", "published", "superseded", "discarded", name="rule_status"), nullable=False
    )
    document: Mapped[dict] = mapped_column(Json, nullable=False)
    source_text: Mapped[str] = mapped_column(Text().with_variant(MEDIUMTEXT(), "mysql"),
                                             nullable=False)
    resolved_codes: Mapped[dict | None] = mapped_column(Json)  # for admins and logs only
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_from_import_id: Mapped[int | None] = mapped_column(ForeignKey("rule_imports.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    acknowledged_warnings: Mapped[list[str] | None] = mapped_column(Json)
    # At most one published version per program or course: MySQL allows many NULLs in a unique
    # index, so drafts are not affected.
    published_key: Mapped[str | None] = mapped_column(
        String(60),
        Computed(
            "IF(status = 'published', "
            "COALESCE(CONCAT('p:', program_slug), CONCAT('c:', course_id)), NULL)",
            persisted=True,
        ),
        unique=True,
    )


# --- Advisor (AI pipeline → AI tables) ------------------------------------------------------


class AdvisorRun(Base):
    __tablename__ = "advisor_runs"
    __table_args__ = (
        Index("ix_advisor_runs_user_created", "user_id", "created_at"),
        Index("ix_advisor_runs_created", "created_at"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    question_flags: Mapped[list[Any] | None] = mapped_column(Json)
    status: Mapped[str] = mapped_column(
        Enum("running", "answered", "incomplete", "unavailable", name="advisor_status"),
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String(60), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(60), nullable=False)
    tool_calls: Mapped[list[Any]] = mapped_column(Json, nullable=False)
    final_output: Mapped[dict | None] = mapped_column(Json)
    response: Mapped[dict | None] = mapped_column(Json)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


# --- Record and plans (Data model → Record entries, Plans) ----------------------------------


class RecordEntry(Base):
    __tablename__ = "record_entries"
    __table_args__ = (
        UniqueConstraint("user_id", "course_id", "term", name="uq_record_entries_course_term"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id"), nullable=False)
    term: Mapped[str] = mapped_column(TermCode, nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("completed", "in_progress", name="record_status"), nullable=False
    )
    grade: Mapped[str | None] = mapped_column(Enum(*GRADES, name="grade"))
    credits: Mapped[Decimal] = mapped_column(Credits, nullable=False)
    at_uw: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_plans_user_name"), TABLE_ARGS)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    programs: Mapped[list[str]] = mapped_column(Json, nullable=False)
    from_advisor_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("advisor_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class PlanEntry(Base):
    __tablename__ = "plan_entries"
    __table_args__ = (
        UniqueConstraint("plan_id", "course_id", "term", name="uq_plan_entries_course_term"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.course_id"), nullable=False)
    term: Mapped[str] = mapped_column(TermCode, nullable=False)
    credits: Mapped[Decimal] = mapped_column(Credits, nullable=False)
