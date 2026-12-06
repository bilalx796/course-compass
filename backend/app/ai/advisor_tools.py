"""The advisor's tools (docs/spec.md, AI pipeline → Advisor tool list).

Every tool runs inside a `RunContext` made per question. It holds the user from the **session**;
no tool takes a user argument. Arguments are validated with Pydantic, and an extra or invalid
argument returns `{"error": "invalid_argument"}` without running the tool. **No tool writes.**
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app import student
from app.ai.client import ToolDecl
from app.courses import InvalidArgument, codes_of, get_course, lookup_code, lookup_codes
from app.courses import search_courses as _search
from app.models import Course, User
from app.rules_store import published_programs
from audit_engine.models import PrereqResult, ProgramAudit
from catalog.codes import codes_in_text, normalize_code
from catalog.terms import format_term, is_term

log = logging.getLogger(__name__)


@dataclass
class RunContext:
    """One question's state. `audits` holds **real** audits, `simulations` the model's trial
    plans, `plan_rerun` the engine's re-run of the final draft plan; they are never mixed."""

    db: Session
    user: User
    today: date
    audits: dict[str, ProgramAudit] = field(default_factory=dict)
    simulations: list[dict[str, Any]] = field(default_factory=list)
    plan_rerun: dict[str, ProgramAudit] = field(default_factory=dict)
    prereqs: dict[str, set[str]] = field(default_factory=dict)  # course code → engine results
    catalog_codes: set[str] = field(default_factory=set)  # codes in checked courses' requisites

    def check_prereqs(self, course_id: str, term: str,
                      planned: Iterable[student.PlannedCourse] = ()) -> PrereqResult:
        """The engine's check, remembered under every code of the course: an answer may say
        prerequisites are met only if this found it (docs/spec.md, Checking the answer)."""
        result = student.prereqs(self.db, self.user, course_id, term, planned)
        for code in codes_of(self.db, course_id):
            self.prereqs.setdefault(code, set()).add(result.result)
        course = self.db.get(Course, course_id)
        if course is not None and course.requisites_text:
            self.catalog_codes |= codes_in_text(course.requisites_text)
        return result

    def program_names(self) -> dict[str, str]:
        return {r.document.program.slug: r.document.program.name
                for r in published_programs(self.db)}


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(Args):
    pass


Slug = Annotated[str, Field(min_length=1, max_length=40)]
Code = Annotated[str, Field(min_length=1, max_length=40)]
Term = Annotated[str, Field(min_length=1, max_length=8)]


class AuditArgs(Args):
    program_slug: Slug


class SearchArgs(Args):
    query: Annotated[str, Field(max_length=200)]
    subject: Annotated[str | None, Field(max_length=40)] = None
    limit: int = 10


class CourseArgs(Args):
    code: Code


class PrereqArgs(Args):
    code: Code
    term: Term


class PlanTerm(Args):
    term: Term
    codes: Annotated[list[Code], Field(min_length=1, max_length=8)]


class SimulateArgs(Args):
    terms: Annotated[list[PlanTerm], Field(min_length=1, max_length=6)]
    programs: Annotated[list[Slug], Field(min_length=1, max_length=3)]


class Citation(Args):
    program_slug: Slug
    requirement_id: Annotated[str, Field(min_length=1, max_length=80)]


class DraftTerm(Args):
    term: Term
    codes: Annotated[list[Code], Field(max_length=20)]


class DraftPlan(Args):
    """Loose on purpose: the limits are checked after the answer, so a plan that breaks one is
    dropped with a reason the student sees, instead of failing the whole answer."""

    terms: Annotated[list[DraftTerm], Field(max_length=20)]
    programs: Annotated[list[Slug], Field(max_length=10)]


class SubmitArgs(Args):
    answer_text: Annotated[str, Field(min_length=1, max_length=2500)]
    cited: Annotated[list[Citation], Field(max_length=20)] = []
    draft_plan: DraftPlan | None = None


# --- implementations ------------------------------------------------------------------------


def _engine(model: BaseModel) -> Any:
    return model.model_dump(mode="json")


def get_record(ctx: RunContext, _: NoArgs) -> Any:
    out = []
    for r in student.record_rows(ctx.db, ctx.user.id):
        course = ctx.db.get(Course, r.course_id)
        out.append({"code": codes_of(ctx.db, r.course_id)[0],
                    "title": course.title if course else "", "term": r.term,
                    "term_name": format_term(r.term), "status": r.status, "grade": r.grade,
                    "credits": float(r.credits), "at_uw": r.at_uw})
    return out


def run_audit(ctx: RunContext, a: AuditArgs) -> Any:
    result = student.audit(ctx.db, ctx.user, a.program_slug)
    if result is None:
        return {"error": "not_found"}
    ctx.audits[a.program_slug] = result
    return _engine(result)


def run_discovery(ctx: RunContext, _: NoArgs) -> Any:
    result = student.discovery(ctx.db, ctx.user)
    for card in result.cards:
        ctx.audits[card.slug] = card
    return _engine(result)


def search_courses(ctx: RunContext, a: SearchArgs) -> Any:
    try:
        hits = _search(ctx.db, a.query, a.subject, a.limit, today=ctx.today, mode="catalog")
    except InvalidArgument:
        return {"error": "invalid_argument"}
    return [{"code": h.code, "title": h.title, "credits": h.credits,
             "typically_offered": h.typically_offered} for h in hits]


def get_course_tool(ctx: RunContext, a: CourseArgs) -> Any:
    return get_course(ctx.db, a.code)


def check_prereqs(ctx: RunContext, a: PrereqArgs) -> Any:
    if not is_term(a.term):
        return {"error": "invalid_argument"}
    code = normalize_code(a.code)
    found = lookup_codes(ctx.db, code) if code else []
    if not found:
        return {"error": "not_found"}
    course = ctx.db.get(Course, found[0].course_id)
    return {**_engine(ctx.check_prereqs(found[0].course_id, a.term)),
            "catalog_requisites": course.requisites_text if course else None}


def planned_courses(db: Session, terms: list[PlanTerm] | list[DraftTerm]
                    ) -> tuple[list[student.PlannedCourse], list[str]]:
    """Plan codes → planned entries (credits = credits_min, or 1 for a 0-credit minimum, which the
    engine can't take), plus the codes that are not active courses."""
    planned, unknown = [], []
    for t in terms:
        for raw in t.codes:
            code = normalize_code(raw)
            course = lookup_code(db, code) if code else None
            if course is None:
                unknown.append(raw)
                continue
            credits = float(course.credits_min) if course.credits_min > 0 else 1.0
            planned.append(student.PlannedCourse(course.course_id, t.term, credits))
    return planned, unknown


def check_plan(ctx: RunContext, plan: DraftPlan | SimulateArgs) -> str | None:
    """The reason a draft plan is dropped, or None if it passes (docs/spec.md, Checking the answer,
    step 3). `simulate_plan` uses it too, so the model hears the reason before it answers."""
    published = set(ctx.program_names())
    if len(plan.terms) > 6:
        return "it has more than 6 terms"
    if not plan.terms:
        return "it has no terms"
    now = student.current_term(ctx.today)
    previous = ""
    for t in plan.terms:
        if not is_term(t.term):
            return f"{t.term} is not a term"
        if t.term <= now:
            return f"{format_term(t.term)} has already started"
        if t.term <= previous:
            return "its terms repeat or are out of order"
        previous = t.term
        if len(t.codes) > 8:
            return f"{format_term(t.term)} has more than 8 courses"
        if not t.codes:
            return f"{format_term(t.term)} has no courses"
        planned_here, _ = planned_courses(ctx.db, [t])
        ids = [p.course_id for p in planned_here]
        if len(set(ids)) != len(ids):
            dup = next(i for i in ids if ids.count(i) > 1)
            return f"{codes_of(ctx.db, dup)[0]} is listed twice in {format_term(t.term)}"
    if len(plan.programs) > 3:
        return "it names more than 3 programs"
    for slug in plan.programs:
        if slug not in published:
            return f"{slug} is not a published program"
    planned, unknown = planned_courses(ctx.db, plan.terms)
    if unknown:
        return f"{unknown[0]} is not a course in the current catalog"
    taken = student.codes_not_plannable_again(ctx.db, ctx.user.id)
    for p in planned:
        course = ctx.db.get(Course, p.course_id)
        codes = set(codes_of(ctx.db, p.course_id))
        if course is not None and not course.repeatable and codes & taken:
            return f"{codes_of(ctx.db, p.course_id)[0]} is already on your record"
    return None


def simulate(ctx: RunContext, programs: list[str], planned: list[student.PlannedCourse]
             ) -> dict[str, Any]:
    """The engine on the record plus `planned`. Returns audits by slug, prerequisite results and
    credits per term. Writes nothing."""
    audits = {}
    for slug in programs:
        result = student.audit(ctx.db, ctx.user, slug, planned)
        if result is not None:
            audits[slug] = result
    credits: dict[str, float] = {}
    for p in planned:
        credits[p.term] = round(credits.get(p.term, 0.0) + p.credits, 2)
    return {"audits": audits,
            "prereqs": [(p, ctx.check_prereqs(p.course_id, p.term, planned))
                        for p in planned],
            "credits_by_term": dict(sorted(credits.items()))}


def simulate_plan(ctx: RunContext, a: SimulateArgs) -> Any:
    if not all(is_term(t.term) for t in a.terms):
        return {"error": "invalid_argument"}
    published = set(ctx.program_names())
    if any(p not in published for p in a.programs):
        return {"error": "not_found"}
    planned, unknown = planned_courses(ctx.db, a.terms)
    if unknown:
        return {"error": "unknown_codes", "codes": unknown}
    if (reason := check_plan(ctx, a)) is not None:
        return {"error": "plan_rejected", "reason": reason}
    sim = simulate(ctx, list(dict.fromkeys(a.programs)), planned)
    ctx.simulations.append(sim)
    return {"projected_audits": [_engine(x) for x in sim["audits"].values()],
            "prereqs": [{"code": codes_of(ctx.db, p.course_id)[0], "term": p.term,
                         "result": _engine(r)} for p, r in sim["prereqs"]],
            "credits_by_term": sim["credits_by_term"]}


# --- registry -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    args: type[Args]
    run: Callable[[RunContext, Any], Any]
    description: str


TOOLS: dict[str, Tool] = {
    "get_record": Tool(NoArgs, get_record, "The student's record entries, ordered by term."),
    "run_audit": Tool(AuditArgs, run_audit,
                      "The engine's audit of one published program against the record."),
    "run_discovery": Tool(NoArgs, run_discovery,
                          "The engine's list of nearby programs for the student."),
    "search_courses": Tool(SearchArgs, search_courses,
                           "Search recent active courses by code, title or description."),
    "get_course": Tool(CourseArgs, get_course_tool,
                       "One course's catalog details. Requisites text is not checked."),
    "check_prereqs": Tool(PrereqArgs, check_prereqs,
                          "The engine's prerequisite check for a course in a term (term code), "
                          "with the catalog's own prerequisite text."),
    "simulate_plan": Tool(SimulateArgs, simulate_plan,
                          "Projects a trial plan with the engine. Nothing is saved."),
}
SUBMIT = "submit_answer"
SUBMIT_DESCRIPTION = "Your final answer. Call it exactly once, at the end."


def declarations() -> list[ToolDecl]:
    decls = [ToolDecl(name, t.description, t.args.model_json_schema())
             for name, t in TOOLS.items()]
    return [*decls, ToolDecl(SUBMIT, SUBMIT_DESCRIPTION, SubmitArgs.model_json_schema())]


def run_tool(ctx: RunContext, name: str, args: dict[str, Any]) -> Any:
    tool = TOOLS.get(name)
    if tool is None:
        return {"error": "unknown_tool"}
    try:
        parsed = tool.args.model_validate(args)
    except ValidationError:
        return {"error": "invalid_argument"}
    try:
        return tool.run(ctx, parsed)
    except Exception:  # one failing tool doesn't end the run; the model sees an error
        log.exception("advisor tool %s failed", name)
        ctx.db.rollback()
        return {"error": "internal_error"}


def _short(value: Any, limit: int = 100) -> str:
    """Model-written argument text shown in a step line: capped (the search limit), never
    rendered as anything but plain text."""
    text = str(value)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def step_line(ctx: RunContext, name: str, args: dict[str, Any], result: Any) -> str:
    """'How I got this': written by code from the call, never by the model."""
    names = ctx.program_names()
    a = args if isinstance(args, dict) else {}
    if name == "get_record":
        line = "Read your record"
    elif name == "run_audit":
        line = f"Audited {names.get(str(a.get('program_slug')), a.get('program_slug'))}"
    elif name == "run_discovery":
        line = "Checked nearby programs"
    elif name == "search_courses":
        line = f'Searched courses for "{_short(a.get("query"))}"'
    elif name == "get_course":
        line = f"Looked up {_short(a.get('code'))}"
    elif name == "check_prereqs":
        term = str(a.get("term"))
        line = (f"Checked prerequisites for {a.get('code')} in "
                f"{format_term(term) if is_term(term) else term}")
    elif name == "simulate_plan":
        terms = a.get("terms")
        line = f"Simulated a {len(terms) if isinstance(terms, list) else 0}-term plan"
    else:
        line = f"Called {name}"
    if isinstance(result, dict) and "error" in result:
        line += f" (failed: {result['error']})"
    return line
