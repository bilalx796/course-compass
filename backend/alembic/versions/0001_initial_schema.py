"""All 11 tables (docs/spec.md, Data model).

Order from Data model → Deletes and migrations: users, sessions → courses, course_codes →
programs and rule_imports (without their FKs to rule_versions), rule_versions, then both FKs →
advisor_runs → record_entries, plans, plan_entries.

Revision ID: 0001
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"}
GRADES = ("A", "AB", "B", "BC", "C", "D", "F", "S", "CR", "P", "T", "U", "N", "W", "I", "NR")
ONE_OWNER = (
    "(kind = 'program' AND program_slug IS NOT NULL AND course_id IS NULL) OR "
    "(kind = 'prereq' AND course_id IS NOT NULL AND program_slug IS NULL)"
)


def _id() -> sa.Column:
    return sa.Column("id", sa.Integer, primary_key=True, autoincrement=True)


def upgrade() -> None:
    op.create_table(
        "users",
        _id(),
        sa.Column("username", sa.String(30), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("student", "admin", name="role"), nullable=False),
        sa.Column("declared_programs", sa.JSON, nullable=False,
                  server_default=sa.text("(JSON_ARRAY())")),
        sa.Column("is_demo", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        **TABLE,
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.CHAR(64), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        **TABLE,
    )

    op.create_table(
        "courses",
        sa.Column("course_id", sa.String(40), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("credits_min", sa.Numeric(3, 1), nullable=False),
        sa.Column("credits_max", sa.Numeric(3, 1), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("requisites_text", sa.Text),
        sa.Column("typically_offered", sa.String(100)),
        sa.Column("breadths", sa.JSON, nullable=False),
        sa.Column("level", sa.JSON),
        sa.Column("gen_ed", sa.JSON),
        sa.Column("ls_credit", sa.JSON),
        sa.Column("repeatable", sa.Boolean, nullable=False),
        sa.Column("last_taught_term", sa.CHAR(4)),
        sa.Column("source_term", sa.CHAR(4)),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("source", sa.Enum("enroll", "guide", "manual", name="course_source"),
                  nullable=False),
        sa.Column("imported_at", sa.DateTime, nullable=False),
        **TABLE,
    )
    op.create_table(
        "course_codes",
        sa.Column("course_id", sa.String(40), sa.ForeignKey("courses.course_id"),
                  primary_key=True),
        sa.Column("code", sa.String(24), primary_key=True),
        sa.Column("subject_short", sa.String(20), nullable=False),
        sa.Column("catalog_number", sa.String(3), nullable=False),
        sa.Column("is_primary", sa.Boolean, nullable=False),
        **TABLE,
    )
    op.create_index("ix_course_codes_code", "course_codes", ["code"])

    op.create_table(
        "programs",
        _id(),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("type", sa.Enum("major", "certificate", name="program_type"), nullable=False),
        sa.Column("catalog_year", sa.CHAR(7), nullable=False),
        sa.Column("source_url", sa.String(300), nullable=False),
        sa.Column("published_version_id", sa.Integer),  # FK added below
        **TABLE,
    )
    op.create_table(
        "rule_imports",
        _id(),
        sa.Column("kind", sa.Enum("program", "prereq", name="rule_kind"), nullable=False),
        sa.Column("program_slug", sa.String(40)),
        sa.Column("course_id", sa.String(40),
                  sa.ForeignKey("courses.course_id", ondelete="RESTRICT", onupdate="RESTRICT")),
        sa.Column("program_form", sa.JSON),
        sa.Column("batch_id", sa.CHAR(36)),
        sa.Column("source_text", mysql.MEDIUMTEXT, nullable=False),
        sa.Column("status", sa.Enum("queued", "running", "succeeded", "failed",
                                    name="import_status"), nullable=False),
        sa.Column("model_id", sa.String(60), nullable=False),
        sa.Column("prompt_version", sa.String(60), nullable=False),
        sa.Column("raw_outputs", sa.JSON),
        sa.Column("instruction_flags", sa.JSON),
        sa.Column("error", sa.String(500)),
        sa.Column("draft_version_id", sa.Integer),  # FK added below
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("finished_at", sa.DateTime),
        sa.CheckConstraint(ONE_OWNER, name="ck_rule_imports_one_owner"),
        **TABLE,
    )
    op.create_index("ix_rule_imports_status", "rule_imports", ["status"])
    op.create_table(
        "rule_versions",
        _id(),
        sa.Column("kind", sa.Enum("program", "prereq", name="rule_kind"), nullable=False),
        sa.Column("program_slug", sa.String(40)),
        sa.Column("course_id", sa.String(40),
                  sa.ForeignKey("courses.course_id", ondelete="RESTRICT", onupdate="RESTRICT")),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", sa.Enum("draft", "published", "superseded", "discarded",
                                    name="rule_status"), nullable=False),
        sa.Column("document", sa.JSON, nullable=False),
        sa.Column("source_text", mysql.MEDIUMTEXT, nullable=False),
        sa.Column("resolved_codes", sa.JSON),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("created_from_import_id", sa.Integer, sa.ForeignKey("rule_imports.id")),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("approved_by", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("approved_at", sa.DateTime),
        sa.Column("acknowledged_warnings", sa.JSON),
        sa.Column(
            "published_key", sa.String(60),
            sa.Computed(
                "IF(status = 'published', "
                "COALESCE(CONCAT('p:', program_slug), CONCAT('c:', course_id)), NULL)",
                persisted=True,
            ),
            unique=True,
        ),
        sa.UniqueConstraint("program_slug", "version", name="uq_rule_versions_program_version"),
        sa.UniqueConstraint("course_id", "version", name="uq_rule_versions_course_version"),
        sa.CheckConstraint(ONE_OWNER, name="ck_rule_versions_one_owner"),
        **TABLE,
    )
    op.create_foreign_key("fk_programs_published_version", "programs", "rule_versions",
                          ["published_version_id"], ["id"])
    op.create_foreign_key("fk_rule_imports_draft_version", "rule_imports", "rule_versions",
                          ["draft_version_id"], ["id"])

    op.create_table(
        "advisor_runs",
        _id(),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("question_flags", sa.JSON),
        sa.Column("status", sa.Enum("running", "answered", "incomplete", "unavailable",
                                    name="advisor_status"), nullable=False),
        sa.Column("model_id", sa.String(60), nullable=False),
        sa.Column("prompt_version", sa.String(60), nullable=False),
        sa.Column("tool_calls", sa.JSON, nullable=False),
        sa.Column("final_output", sa.JSON),
        sa.Column("response", sa.JSON),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("error", sa.String(500)),
        sa.Column("created_at", sa.DateTime, nullable=False),
        **TABLE,
    )
    op.create_index("ix_advisor_runs_user_created", "advisor_runs", ["user_id", "created_at"])
    op.create_index("ix_advisor_runs_created", "advisor_runs", ["created_at"])

    op.create_table(
        "record_entries",
        _id(),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("course_id", sa.String(40), sa.ForeignKey("courses.course_id"),
                  nullable=False),
        sa.Column("term", sa.CHAR(4), nullable=False),
        sa.Column("status", sa.Enum("completed", "in_progress", name="record_status"),
                  nullable=False),
        sa.Column("grade", sa.Enum(*GRADES, name="grade")),
        sa.Column("credits", sa.Numeric(3, 1), nullable=False),
        sa.Column("at_uw", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("user_id", "course_id", "term", name="uq_record_entries_course_term"),
        **TABLE,
    )
    op.create_table(
        "plans",
        _id(),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("programs", sa.JSON, nullable=False),
        sa.Column("from_advisor_run_id", sa.Integer,
                  sa.ForeignKey("advisor_runs.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_plans_user_name"),
        **TABLE,
    )
    op.create_table(
        "plan_entries",
        _id(),
        sa.Column("plan_id", sa.Integer, sa.ForeignKey("plans.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("course_id", sa.String(40), sa.ForeignKey("courses.course_id"),
                  nullable=False),
        sa.Column("term", sa.CHAR(4), nullable=False),
        sa.Column("credits", sa.Numeric(3, 1), nullable=False),
        sa.UniqueConstraint("plan_id", "course_id", "term", name="uq_plan_entries_course_term"),
        **TABLE,
    )


def downgrade() -> None:
    for table in ("plan_entries", "plans", "record_entries", "advisor_runs"):
        op.drop_table(table)
    op.drop_constraint("fk_rule_imports_draft_version", "rule_imports", type_="foreignkey")
    op.drop_constraint("fk_programs_published_version", "programs", type_="foreignkey")
    for table in ("rule_versions", "rule_imports", "programs", "course_codes", "courses",
                  "sessions", "users"):
        op.drop_table(table)
