"""The advisor (docs/spec.md, AI pipeline → Advisor flow, Checking the answer, Failure behavior).

One question → one run: limits, a tool loop under a hard 60 s deadline, then checks that make the
engine — never the model — the source of every number, status and plan result. Each question
stands alone; there is no conversation memory.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import student
from app.ai import advisor_tools as tools
from app.ai.client import ChatTurn, Message, ModelClient, ModelUnavailable, ToolResult
from app.ai.guards import find_instruction_lines, wrap_untrusted
from app.ai.placeholders import Stores, fill
from app.courses import codes_of
from app.models import AdvisorRun, Course, User
from app.rules_store import published_programs
from app.users import utcnow
from catalog.terms import format_term, is_term

log = logging.getLogger(__name__)

PROMPT_VERSION = "advisor.v1"
SYSTEM_PROMPT = (Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md").read_text()
TEMPERATURE = 0.2

MAX_QUESTION = 1000
PER_STUDENT_HOUR = 20
APP_PER_DAY = 500
MAX_TOOL_CALLS = 8
MAX_TURNS = 6
DEADLINE_S = 60.0
TURN_TIMEOUT_S = 20.0
MIN_FOR_TURN_S = 15.0
MIN_FOR_FORCED_S = 5.0
RETRY_WAIT_S = 2.0
MIN_AFTER_RETRY_WAIT_S = 12.0
RESULT_LOG_BYTES = 4096

LIMIT_MESSAGE = "The advisor has reached its limit for now. Your audit and planner still work."
UNAVAILABLE_MESSAGE = "The advisor is unavailable right now. Your audit and planner still work."
BLOCKED_MESSAGE = "The advisor couldn't answer that question."
INCOMPLETE_MESSAGE = "The advisor couldn't finish this one. Try a narrower question."
PLAN_DROPPED = "The draft plan was removed because it failed our checks: "

_start_lock = threading.Lock()  # one uvicorn worker, so a process lock is enough


class QuestionRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# --- step 1–2: ask and limits ---------------------------------------------------------------


def clean_question(question: str) -> str:
    q = question.strip()
    if not 1 <= len(q) <= MAX_QUESTION:
        raise QuestionRefused(422, "validation_error",
                              f"Ask in 1–{MAX_QUESTION} characters.")
    return q


def start_run(db: Session, user: User, question: str, model_id: str,
              now: Callable[[], datetime] = utcnow) -> AdvisorRun:
    """Checks both limits and inserts the `running` row inside one lock, so parallel requests
    can't all pass. Refused questions are not stored."""
    with _start_lock:
        # End any open transaction first: under MySQL's REPEATABLE READ the counts would
        # otherwise come from a snapshot taken before this lock, missing runs other requests just
        # inserted, and parallel requests would all pass.
        db.commit()
        t = now()
        mine = db.scalar(select(func.count()).select_from(AdvisorRun).where(
            AdvisorRun.user_id == user.id, AdvisorRun.created_at > t - timedelta(hours=1)))
        everyone = db.scalar(select(func.count()).select_from(AdvisorRun).where(
            AdvisorRun.created_at > t - timedelta(hours=24)))
        if (mine or 0) >= PER_STUDENT_HOUR or (everyone or 0) >= APP_PER_DAY:
            raise QuestionRefused(429, "rate_limited", LIMIT_MESSAGE)
        run = AdvisorRun(user_id=user.id, question=question,
                         question_flags=[f.__dict__ for f in find_instruction_lines(question)],
                         status="running", model_id=model_id, prompt_version=PROMPT_VERSION,
                         tool_calls=[], created_at=t)
        db.add(run)
        db.commit()
        return run


def fail_interrupted(db: Session) -> int:
    """At start-up: runs still `running` were cut off by a restart."""
    result = db.execute(update(AdvisorRun).where(AdvisorRun.status == "running")
                        .values(status="unavailable", error="interrupted"))
    db.commit()
    return result.rowcount or 0


# --- step 4: context ------------------------------------------------------------------------


def context_message(db: Session, user: User, question: str, today: date) -> str:
    """Today, the current term, declared and published programs, and the wrapped question. No
    name, email or user id: the record comes only through `get_record`."""
    published = [r.document.program for r in published_programs(db)]
    by_declared = {p.declared_name: p.slug for p in published}
    term = student.current_term(today)
    lines = [f"Today is {today.isoformat()}. The current term is {format_term(term)} ({term}).",
             "", "The student's declared programs:"]
    declared = list(user.declared_programs or [])
    for name in declared:
        slug = by_declared.get(name)
        lines.append(f"- {name}: slug {slug}" if slug else f"- {name}: not modeled")
    if not declared:
        lines.append("- none")
    lines += ["", "Published programs (slug, name, type, catalog year):"]
    lines += [f"- {p.slug}, {p.name}, {p.type}, {p.catalog_year}" for p in published] or ["- none"]
    lines += ["", wrap_untrusted("question", question)]
    return "\n".join(lines)


# --- step 5: the loop -----------------------------------------------------------------------


@dataclass
class Loop:
    client: ModelClient
    ctx: tools.RunContext
    started: float
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    messages: list[Message] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)  # [{name, args, result}]
    steps: list[str] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    model_id: str | None = None
    tool_count: int = 0  # not counting submit_answer
    forced: bool = False  # the answer came from the forced submit_answer turn

    def remaining(self) -> float:
        return DEADLINE_S - (self.clock() - self.started)

    def _call(self, force_tool: str | None) -> ChatTurn:
        return self.client.chat(system=SYSTEM_PROMPT, messages=list(self.messages),
                                tools=tools.declarations(), force_tool=force_tool,
                                timeout_s=min(TURN_TIMEOUT_S, self.remaining() - 3.0),
                                temperature=TEMPERATURE, retry=False)

    def chat(self, force_tool: str | None) -> ChatTurn:
        """One model turn. The retry is decided here, after the failure, so it never runs past
        the deadline, and always gets a fresh timeout: a 429 or 5xx only if ≥ 12 s are left after
        the 2 s wait; a timeout at once, only if ≥ 15 s are left. A failed call added nothing to
        `messages`, so the retry sends the same conversation."""
        try:
            turn = self._call(force_tool)
        except ModelUnavailable as exc:
            if exc.reason == "timeout" and self.remaining() >= MIN_FOR_TURN_S:
                log.info("advisor: model call timed out with %.0f s left; retrying once",
                         self.remaining())
            elif exc.reason in ("rate_limited", "server_error") and \
                    self.remaining() - RETRY_WAIT_S >= MIN_AFTER_RETRY_WAIT_S:
                self.sleep(RETRY_WAIT_S)
            else:
                raise
            turn = self._call(force_tool)
        self.tokens_in += turn.input_tokens or 0
        self.tokens_out += turn.output_tokens or 0
        self.latency_ms += turn.latency_ms
        self.model_id = turn.model_id
        self.messages.append(Message.from_turn(turn))
        return turn

    def handle(self, turn: ChatTurn) -> tools.SubmitArgs | None:
        """Runs the turn's tool calls in order; returns a valid submit_answer if one came."""
        results: list[ToolResult] = []
        final: tools.SubmitArgs | None = None
        for call in turn.tool_calls:
            if call.name == tools.SUBMIT:
                if final is None:
                    try:
                        final = tools.SubmitArgs.model_validate(call.args)
                        result: Any = {"ok": True}
                    except ValidationError:
                        result = {"error": "invalid_argument"}
                else:
                    result = {"error": "already_submitted"}
                results.append(ToolResult(call.name, result))
                continue
            self.tool_count += 1
            if self.tool_count > MAX_TOOL_CALLS:
                result = {"error": "tool_limit_reached"}
            else:
                result = tools.run_tool(self.ctx, call.name, call.args)
            self.steps.append(tools.step_line(self.ctx, call.name, call.args, result))
            self.calls.append({"name": call.name, "args": call.args, "result": _cut(result)})
            results.append(ToolResult(call.name, result))
        if results:
            self.messages.append(Message(role="tool", tool_results=results))
        return final

    def run(self) -> tools.SubmitArgs | None:
        """The loop. Returns the answer, or None for `incomplete`. Model failures raise
        `ModelUnavailable`."""
        turns = 0
        while turns < MAX_TURNS and self.tool_count < MAX_TOOL_CALLS:
            if self.remaining() < MIN_FOR_TURN_S:
                break
            turn = self.chat(None)
            turns += 1
            final = self.handle(turn)
            if final is not None:
                return final
            if not turn.tool_calls:  # text and no tool call
                break
        if self.remaining() < MIN_FOR_FORCED_S:
            return None
        self.forced = True
        return self.handle(self.chat(tools.SUBMIT))


def _cut(result: Any) -> Any:
    text = json.dumps(result, ensure_ascii=False, default=str)
    return result if len(text.encode()) <= RESULT_LOG_BYTES else \
        text.encode()[:RESULT_LOG_BYTES].decode(errors="ignore") + "…"


# --- step 6: checking the answer ------------------------------------------------------------


def check_plan(ctx: tools.RunContext, plan: tools.DraftPlan) -> str | None:
    """The reason the draft plan is dropped, or None if it passes (step 3)."""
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
        planned_here, _ = tools.planned_courses(ctx.db, [t])
        ids = [p.course_id for p in planned_here]
        if len(set(ids)) != len(ids):
            dup = next(i for i in ids if ids.count(i) > 1)
            return f"{codes_of(ctx.db, dup)[0]} is listed twice in {format_term(t.term)}"
    if len(plan.programs) > 3:
        return "it names more than 3 programs"
    for slug in plan.programs:
        if slug not in published:
            return f"{slug} is not a published program"
    planned, unknown = tools.planned_courses(ctx.db, plan.terms)
    if unknown:
        return f"{unknown[0]} is not a course in the current catalog"
    record = student.record_rows(ctx.db, ctx.user.id)
    taken = {c for r in record for c in codes_of(ctx.db, r.course_id)}
    for p in planned:
        course = ctx.db.get(Course, p.course_id)
        codes = set(codes_of(ctx.db, p.course_id))
        if course is not None and not course.repeatable and codes & taken:
            return f"{codes_of(ctx.db, p.course_id)[0]} is already on your record"
    return None


def plan_card(ctx: tools.RunContext, plan: tools.DraftPlan) -> dict[str, Any]:
    """Re-runs the draft with the engine, exactly as simulate_plan, for its programs plus the
    student's published declared programs. Fills `ctx.plan_rerun`."""
    planned, _ = tools.planned_courses(ctx.db, plan.terms)
    slugs = list(dict.fromkeys([*plan.programs, *student.declared_slugs(ctx.db, ctx.user)]))
    sim = tools.simulate(ctx, slugs, planned)
    ctx.plan_rerun = dict(sim["audits"])
    prereq = {(p.course_id, p.term): r for p, r in sim["prereqs"]}
    terms = []
    for t in plan.terms:
        courses = []
        for p in planned:
            if p.term != t.term:
                continue
            r = prereq[(p.course_id, p.term)]
            courses.append({"course_id": p.course_id, "code": codes_of(ctx.db, p.course_id)[0],
                            "credits": p.credits, "prereq": r.result, "prereq_note": r.note,
                            "warning": r.result in ("not_met", "needs_review")})
        terms.append({"term": t.term, "term_name": format_term(t.term), "courses": courses})
    return {"terms": terms, "programs": [
        {"slug": s, "name": a.name, "x": a.x_of_y.x, "y": a.x_of_y.y,
         "courses_remaining": a.courses_remaining, "status": a.status}
        for s, a in sim["audits"].items()],
        "draft_programs": list(plan.programs),
        "credits_by_term": sim["credits_by_term"]}


def citations(ctx: tools.RunContext, cited: list[tools.Citation]) -> list[dict[str, Any]]:
    """Only citations naming a requirement the engine produced this run; label and status always
    come from the engine. A real audit wins over the plan re-run."""
    out = []
    for c in cited:
        node, projected = None, False
        for store, is_plan in ((ctx.audits, False), (ctx.plan_rerun, True)):
            a = store.get(c.program_slug)
            match = next((n for n in [*a.requirements, *a.to_declare]
                          if n.id == c.requirement_id), None) if a else None
            if match is not None:
                node, projected, audit_ = match, is_plan, a
                break
        if node is None:
            log.info("advisor: dropped citation %s/%s", c.program_slug, c.requirement_id)
            continue
        label = node.label + (" (projected, with the draft plan)" if projected else "")
        out.append({"program_slug": c.program_slug, "program_name": audit_.name,
                    "requirement_id": node.id, "label": label, "status": node.status})
    return out


def build_answer(ctx: tools.RunContext, final: tools.SubmitArgs, steps: list[str]
                 ) -> dict[str, Any]:
    plan, dropped = None, None
    if final.draft_plan is not None:
        reason = check_plan(ctx, final.draft_plan)
        if reason is None:
            plan = plan_card(ctx, final.draft_plan)
        else:
            dropped = PLAN_DROPPED + reason + "."
    stores = Stores(audits=ctx.audits, plan_rerun=ctx.plan_rerun,
                    plan_terms=len(plan["terms"]) if plan else None,
                    plan_credits=plan["credits_by_term"] if plan else {})
    cited = citations(ctx, final.cited)
    years = {s: a.catalog_year for s, a in {**ctx.plan_rerun, **ctx.audits}.items()}
    return {"status": "answered", "sentences": fill(final.answer_text, stores),
            "citations": cited, "plan": plan, "plan_dropped_reason": dropped, "steps": steps,
            "catalog_years": dict(sorted(years.items()))}


def uncited_forced(loop: Loop, final: tools.SubmitArgs) -> bool:
    """A forced answer with no valid citation in a run that holds an audit it could cite
    (docs/spec.md, AI pipeline → Advisor flow, step 5). Forced turns can come back as filler."""
    return loop.forced and bool(loop.ctx.audits) and not citations(loop.ctx, final.cited)


def _message_response(status: str, message: str, steps: list[str]) -> dict[str, Any]:
    return {"status": status, "sentences": [{"text": message, "verified": True}],
            "citations": [], "plan": None, "plan_dropped_reason": None, "steps": steps,
            "catalog_years": {}}


# --- the whole flow -------------------------------------------------------------------------


def ask(db: Session, user: User, question: str, client: ModelClient, *, today: date,
        started: float | None = None, clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep, model_id: str = "unknown"
        ) -> dict[str, Any]:
    """Steps 1–7. Raises `QuestionRefused` (not stored) for a bad question or a limit; every
    other outcome is stored and returned with its status."""
    started = clock() if started is None else started
    q = clean_question(question)
    run = start_run(db, user, q, model_id)
    ctx = tools.RunContext(db=db, user=user, today=today)
    loop = Loop(client=client, ctx=ctx, started=started, clock=clock, sleep=sleep)
    loop.messages.append(Message(role="user", text=context_message(db, user, q, today)))
    final, error = None, None
    try:
        final = loop.run()
        if final is None or uncited_forced(loop, final):
            if final is not None:
                error = "forced_answer_uncited"
                log.info("advisor run %s: forced answer with no valid citation", run.id)
            response, status = _message_response("incomplete", INCOMPLETE_MESSAGE,
                                                 loop.steps), "incomplete"
        else:
            response, status = build_answer(ctx, final, loop.steps), "answered"
    except ModelUnavailable as exc:
        error = exc.reason if not exc.detail else f"{exc.reason}: {exc.detail}"
        message = BLOCKED_MESSAGE if exc.reason == "blocked" else UNAVAILABLE_MESSAGE
        response, status = _message_response("unavailable", message, loop.steps), "unavailable"
    except Exception as exc:  # a bug must not leave the run `running` (it counts toward limits)
        log.exception("advisor run %s failed", run.id)
        db.rollback()
        final, error = None, f"internal: {type(exc).__name__}"
        response, status = (_message_response("unavailable", UNAVAILABLE_MESSAGE, loop.steps),
                            "unavailable")
    run.status = status
    run.tool_calls = loop.calls
    run.final_output = final.model_dump(mode="json") if final is not None else None
    run.response = response
    run.input_tokens, run.output_tokens = loop.tokens_in, loop.tokens_out
    run.latency_ms = loop.latency_ms
    run.model_id = (loop.model_id or model_id)[:60]
    run.error = error[:500] if error else None
    db.commit()
    return {"run_id": run.id, **response}

