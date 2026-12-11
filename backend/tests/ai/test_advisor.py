"""Advisor tests (docs/spec.md, AI pipeline → AI tests). The model is always a scripted MockModel;
students, records and the program are synthetic and illustrative (tests/api/conftest.py; today is
2026-11-29, current term 1272)."""

from __future__ import annotations

import threading
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import student
from app.ai import advisor
from app.ai import advisor_tools as tools
from app.ai.client import ChatTurn, ModelUnavailable, ToolCall
from app.ai.mock import MockModel
from app.ai.placeholders import Stores, fill, has_bare_number
from app.db import get_engine
from app.models import AdvisorRun, User
from app.users import utcnow
from tests.api.conftest import TODAY, WEB, People, add, needs_mysql
from tests.smoke_inputs import TOOL_SMOKE

SLUG = "illustrative"


def turn(*calls: tuple[str, dict[str, Any]], text: str = "") -> ChatTurn:
    return ChatTurn(text=text, tool_calls=[ToolCall(n, a) for n, a in calls], raw=None,
                    input_tokens=10, output_tokens=5, latency_ms=100, model_id="mock-model")


def submit(answer: str = "Here is what I found.", **extra: Any) -> tuple[str, dict[str, Any]]:
    return ("submit_answer", {"answer_text": answer, **extra})


class Clock:
    def __init__(self, t: float = 0.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def user(s: Session, name: str = "synthetic_a") -> User:
    return s.scalars(select(User).where(User.username == name)).one()


def ask(script: list, name: str = "synthetic_a", **kw: Any) -> tuple[dict, MockModel]:
    model = MockModel(script)
    with Session(get_engine()) as s:
        out = advisor.ask(s, user(s, name), kw.pop("question", "What should I take next?"),
                          model, today=TODAY, **kw)
    return out, model


def stored(run_id: int) -> AdvisorRun:
    with Session(get_engine()) as s:
        run = s.get(AdvisorRun, run_id)
        assert run is not None
        s.expunge(run)
        return run


# --- no database ----------------------------------------------------------------------------


def test_no_tool_declaration_has_a_user_parameter() -> None:
    for decl in tools.declarations():
        props = decl.parameters.get("properties", {})
        assert not any("user" in p for p in props), decl.name


def test_a_user_id_argument_is_invalid() -> None:
    assert tools.run_tool(None, "get_record", {"user_id": 2}) == {"error": "invalid_argument"}  # type: ignore[arg-type]
    assert tools.run_tool(None, "run_audit", {"program_slug": SLUG, "user_id": 2}) == \
        {"error": "invalid_argument"}  # type: ignore[arg-type]


def test_every_tool_has_smoke_inputs() -> None:
    assert set(TOOL_SMOKE) == set(tools.TOOLS)


@pytest.mark.parametrize(("sentence", "unverified"), [
    ("You need 2 more courses.", True),
    ("You need two more.", True),
    ("Take COMP SCI 577 in Fall 2027.", False),
    ("Take one of COMP SCI 540 or COMP SCI 577 (catalog 2026-27).", False),
    ("COMP SCI 540 or 577.", True),
])
def test_bare_numbers(sentence: str, unverified: bool) -> None:
    assert has_bare_number(sentence) is unverified


def test_unknown_placeholder_is_unavailable_and_unverified() -> None:
    empty = Stores(audits={}, plan_rerun={}, plan_terms=None, plan_credits={})
    assert fill("You have {{audit:nope:x}} done. All good.", empty) == [
        {"text": "You have [unavailable] done.", "verified": False},
        {"text": "All good.", "verified": True}]


def test_plan_sentences_go_when_no_plan_was_kept() -> None:
    text = "Two are left. The plan has {{plan:terms}} terms and {{ plan:x:y }} done. All good."
    none = Stores(audits={}, plan_rerun={}, plan_terms=None, plan_credits={})
    assert [s["text"] for s in fill(text, none)] == ["Two are left.", "All good."]
    kept = Stores(audits={}, plan_rerun={}, plan_terms=2, plan_credits={})
    assert fill("{{plan:terms}} terms.", kept) == [{"text": "2 terms.", "verified": True}]


def _named() -> Stores:
    def node(id_: str, label: str) -> SimpleNamespace:
        return SimpleNamespace(id=id_, label=label, status="not_yet")

    audit = SimpleNamespace(slug="cs-bs", name="Computer Sciences, BS", to_declare=[],
                            requirements=[
        node("lin_alg", "Linear Algebra (one)"), node("found_math", "Foundational Math"),
        node("electives", "Electives (two)")],
                            constraints=[node("total39", "39 total credits in the major")])
    return Stores(audits={"cs-bs": audit}, plan_rerun={},  # type: ignore[dict-item]
                  plan_terms=None, plan_credits={})


@pytest.mark.parametrize(("text", "shown"), [
    ("Linear Algebra (lin_alg) is left.", "Linear Algebra is left."),
    ("Your found_math is done.", "Your Foundational Math is done."),
    ("The electives are left.", "The electives are left."),  # an ordinary word
    ("Only total39 is left in cs-bs.",
     "Only 39 total credits in the major is left in Computer Sciences, BS."),
    ("It is {{req:cs-bs:lin_alg:status}}.", "It is Not Yet."),  # placeholders are untouched
    ("1. Linear Algebra", "Linear Algebra"),
])
def test_internal_names_and_list_markers_never_reach_the_student(text: str, shown: str) -> None:
    assert fill(text, _named()) == [{"text": shown, "verified": True}]


@pytest.mark.parametrize(("text", "verified"), [
    ("39 total credits in the major is {{req:cs-bs:total39:status}}.", True),
    ("Electives (two) is left.", True),
    ("39 total credits in the major is left, and you need 12 more.", False),
    ("You need 39 credits.", False),  # not the name
    ("139 total credits in the major.", False),
    ("39 Total Credits in the Major is left.", False),  # exact capitals only
])
def test_a_number_in_a_requirement_name_is_the_engines(text: str, verified: bool) -> None:
    assert fill(text, _named())[0]["verified"] is verified


def test_a_constraint_is_named_filled_and_cited_like_a_requirement() -> None:
    """cs-bs's 39 credits is a constraint (docs/spec.md, Checking the answer)."""
    assert fill("39 total credits in the major is {{req:cs-bs:total39:status}}.", _named()) == [
        {"text": "39 total credits in the major is Not Yet.", "verified": True}]
    ctx = SimpleNamespace(audits=_named().audits, plan_rerun={})
    cited = [tools.Citation(program_slug="cs-bs", requirement_id="total39")]
    assert advisor.citations(ctx, cited) == [  # type: ignore[arg-type]
        {"program_slug": "cs-bs", "program_name": "Computer Sciences, BS",
         "requirement_id": "total39", "label": "39 total credits in the major",
         "status": "not_yet"}]


@pytest.mark.parametrize(("text", "result", "verified"), [
    ("You have satisfied the requisites to take COMP SCI 400 (after COMP SCI 300).",
     "not_checked", False),
    ("You have satisfied the requisites to take COMP SCI 400 (after COMP SCI 300).", "met", True),
    ("You meet the prerequisites for COMP SCI 400.", "met_if_planned", False),
    ("You are eligible to take COMP SCI 400 and MATH 340.", "met", False),  # 340 never checked
    ("The prerequisites are met.", "met", True),
    ("The prerequisites are met.", "not_met", False),
    ("You do not meet the prerequisites for COMP SCI 400.", "not_met", True),
    ("Once you finish COMP SCI 300, you meet the prerequisites for COMP SCI 400.",
     "not_checked", True),
    ("COMP SCI 252 has no prerequisites listed.", "not_checked", True),
    ("You have met all prerequisites to declare the certificate.", "not_checked", True),
])
def test_prerequisite_claims_need_the_engine(text: str, result: str, verified: bool) -> None:
    stores = Stores(audits={}, plan_rerun={}, plan_terms=None, plan_credits={},
                    prereqs={"COMP SCI 400": {result}}, on_record=frozenset({"COMP SCI 300"}))
    assert fill(text, stores) == [{"text": text, "verified": verified}]


# The engine's results for demo_cs_early in the Dec 5 eval run (docs/evaluation.md, failure 9).
_EARLY = {"COMP SCI 240": {"met"}, "COMP SCI 252": {"none_listed"}, "COMP SCI 400": {"not_met"},
          "COMP SCI 577": {"not_met"}}


def _early(catalog_codes=frozenset({"MATH 217", "MATH 221"}), prereqs=None) -> Stores:
    return Stores(audits={}, plan_rerun={}, plan_terms=None, plan_credits={},
                  prereqs=_EARLY if prereqs is None else prereqs,
                  on_record=frozenset({"MATH 221", "MATH 222", "COMP SCI 300"}),
                  catalog_codes=catalog_codes)


@pytest.mark.parametrize(("text", "verified"), [
    # the 9 distinct claim sentences the Dec 5 run marked; all but the first are true
    ("You can meet the prerequisites for COMP SCI 577 in future terms by taking COMP SCI 240, "
     "whose prerequisite you have met, and COMP SCI 400 once you finish COMP SCI 300.", False),
    ("For Basic Computer Sciences, you meet the prerequisites for COMP SCI 240 and COMP SCI 252, "
     "and you can take COMP SCI 400 once you finish COMP SCI 300.", True),
    ("You meet the prerequisites for COMP SCI 240, which are MATH 217 or 221.", True),
    ("You meet the prerequisite of MATH 217 or 221 for COMP SCI 240, and COMP SCI 252 has no "
     "prerequisites listed.", True),
    ("- Basic Computer Sciences: you meet the prerequisites for COMP SCI 240 (prerequisites: "
     "MATH 217 or 221), COMP SCI 252 has no prerequisites listed, and once you finish COMP SCI 300 "
     "you will be eligible for COMP SCI 400.", True),
    ("You meet the prerequisites for COMP SCI 240 (MATH 217 or 221).", True),
    ("In Basic Computer Sciences, you meet prerequisites for COMP SCI 240, COMP SCI 252 has no "
     "prerequisites listed, and you can take COMP SCI 400 once you finish COMP SCI 300.", True),
    ("Under Basic Computer Sciences, you meet the prerequisites of MATH 217 or 221 for "
     "COMP SCI 240, and COMP SCI 252 has no prerequisites listed.", True),
    ("Under Basic Computer Sciences, COMP SCI 252 has no prerequisites listed, and you meet the "
     "prerequisite of MATH 221 for COMP SCI 240; once you finish COMP SCI 300, its prerequisite "
     "allows you to take COMP SCI 400.", True),
    # what must stay unverified
    ("You meet the prerequisites for COMP SCI 240 and COMP SCI 400.", False),  # 400 not met
    ("You meet the prerequisites for COMP SCI 577 and COMP SCI 400.", False),
    ("You meet its prerequisites, MATH 217 or 221.", False),  # names no course: all of them count
    ("You meet the prerequisites for COMP SCI 240 and can enroll in COMP SCI 577 next term.",
     False),
    ("You meet the prerequisites for COMP SCI 240; you can take COMP SCI 400 next.", False),
    ("You meet the prerequisites for COMP SCI 240, and after you finish it, take COMP SCI 400.",
     True),
])
def test_a_claim_needs_results_only_for_the_courses_it_is_about(text: str, verified: bool) -> None:
    assert fill(text, _early())[0]["verified"] is verified


def test_577_and_400_stays_unverified_when_only_577_was_checked() -> None:
    stores = _early(catalog_codes=frozenset({"COMP SCI 367", "COMP SCI 400"}),
                    prereqs={"COMP SCI 577": {"met"}})
    text = "You meet the prerequisites for COMP SCI 577 and COMP SCI 400."
    assert fill(text, stores)[0]["verified"] is False


@pytest.mark.parametrize(("text", "codes", "verified"), [
    ("COMP SCI 240 requires MATH 217 or 221.", {"MATH 217", "MATH 221"}, True),
    ("COMP SCI 240 requires MATH 217 or 221.", frozenset(), False),  # nothing checked names it
    ("COMP SCI 240 requires MATH 217 or 999.", {"MATH 217", "MATH 221"}, False),
    ("It needs STAT/MATH 309 or 431.", {"MATH 431"}, True),  # cross-listed subjects carry forward
    ("COMP SCI 240 requires MATH 217 or 221, and you need 2 more courses.",
     {"MATH 217", "MATH 221"}, False),  # other numbers still count
])
def test_catalog_shorthand_is_not_a_bare_number(text: str, codes: set, verified: bool) -> None:
    assert has_bare_number(text, frozenset(codes)) is not verified


def _course_labels(catalog_codes: frozenset[str]) -> Stores:
    """cs-bs has one-course requirements whose label is the code ("MATH 341")."""
    def node(id_: str, label: str) -> SimpleNamespace:
        return SimpleNamespace(id=id_, label=label, status="not_yet")

    audit = SimpleNamespace(slug="cs-bs", name="Computer Sciences, BS", to_declare=[],
                            requirements=[
        node("la340", "MATH 340"), node("la341", "MATH 341"), node("la222", "MATH 222"),
        node("lin_alg", "Linear Algebra (one)"),
        node("el536", "COMP SCI 536 or 538")], constraints=[])
    return Stores(audits={"cs-bs": audit}, plan_rerun={},  # type: ignore[dict-item]
                  plan_terms=None, plan_credits={}, catalog_codes=catalog_codes)


# MATH 340's catalog text: "MATH 222. Not open to students with credit for MATH 341, 345, or 375"
_MATH_340 = frozenset({"MATH 222", "MATH 341", "MATH 345", "MATH 375"})


@pytest.mark.parametrize(("text", "codes", "verified"), [
    # the Dec 6 eval run marked this true sentence in 8 of 15 answers
    ("For Linear Algebra, MATH 340 requires MATH 222 (not open to students with credit for "
     "MATH 341, 345, or 375).", _MATH_340, True),
    ("Not open to students with credit for MATH 341, 345, or 375).", _MATH_340, True),
    ("MATH 340 is not open to students with credit for MATH 341, 345, or 375.", frozenset(), False),
    ("MATH 340 is not open to students with credit for MATH 341, 345, or 999.", _MATH_340, False),
    # a label holding shorthand is still blanked when its number is also catalog shorthand
    ("Electives include COMP SCI 536 or 538.", frozenset({"COMP SCI 538"}), True),
    ("Electives include COMP SCI 536 or 538.", frozenset(), True),
])
def test_catalog_shorthand_is_read_before_labels_are_blanked(text: str, codes: frozenset,
                                                             verified: bool) -> None:
    assert fill(text, _course_labels(codes))[0]["verified"] is verified


def test_a_prerequisite_claim_with_nothing_checked_is_unverified() -> None:
    empty = Stores(audits={}, plan_rerun={}, plan_terms=None, plan_credits={})
    assert fill("The prerequisites are met.", empty)[0]["verified"] is False


# --- the loop -------------------------------------------------------------------------------


@needs_mysql
def test_each_run_sees_only_its_own_record(people: People) -> None:
    assert add(people.a, "900400", "1264").status_code == 201
    assert add(people.b, "900520", "1264").status_code == 201
    for name, code in (("synthetic_a", "COMP SCI 400"), ("synthetic_b", "COMP SCI 520")):
        out, _ = ask([turn(("get_record", {})), turn(submit())], name)
        [call] = stored(out["run_id"]).tool_calls
        assert [e["code"] for e in call["result"]] == [code]


@needs_mysql
def test_tools_never_write(people: People) -> None:
    add(people.a, "900400", "1264")
    tables = [t for t in ("users", "sessions", "courses", "course_codes", "record_entries",
                          "plans", "plan_entries", "rule_versions", "rule_imports", "programs")]

    def counts() -> dict[str, int]:
        with get_engine().connect() as c:
            return {t: c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in tables}

    before = counts()
    with Session(get_engine()) as s:
        ctx = tools.RunContext(db=s, user=user(s), today=TODAY)
        for name, args in TOOL_SMOKE.items():
            result = tools.run_tool(ctx, name, args)
            assert not (isinstance(result, dict) and result.get("error") == "invalid_argument"), \
                name
    assert counts() == before


@needs_mysql
def test_ten_tool_calls_run_eight_then_force_submit(people: People) -> None:
    out, model = ask([turn(*[("get_record", {})] * 10), turn(submit())])
    run = stored(out["run_id"])
    assert [c["result"] == {"error": "tool_limit_reached"} for c in run.tool_calls] == \
        [False] * 8 + [True] * 2
    assert [c["force_tool"] for c in model.calls] == [None, "submit_answer"]
    assert out["status"] == "answered" and len(out["steps"]) == 10
    assert out["steps"][-1] == "Read your record (failed: tool_limit_reached)"


@needs_mysql
def test_a_model_that_never_submits_is_incomplete(people: People) -> None:
    out, model = ask([turn(("get_record", {}))] * 6 + [turn(text="I'm not sure.")])
    assert out["status"] == "incomplete"
    assert len(model.calls) == 7 and model.calls[-1]["force_tool"] == "submit_answer"
    assert stored(out["run_id"]).status == "incomplete"


@needs_mysql
def test_text_without_a_tool_call_gets_one_forced_turn(people: People) -> None:
    out, model = ask([turn(text="Let me think."), turn(submit())])
    assert out["status"] == "answered"
    assert [c["force_tool"] for c in model.calls] == [None, "submit_answer"]


AUDIT = ("run_audit", {"program_slug": SLUG})
THEORY = {"program_slug": SLUG, "requirement_id": "theory"}
MADE_UP = {"program_slug": SLUG, "requirement_id": "made_up"}


def forced(first: ChatTurn, answer: tuple[str, dict[str, Any]]) -> dict:
    """`first`, then text with no tool call, so the answer comes from the forced turn."""
    out, model = ask([first, turn(text="Let me think."), turn(answer)])
    assert model.calls[-1]["force_tool"] == "submit_answer"
    return out


@needs_mysql
@pytest.mark.parametrize("cited", [[], [MADE_UP]])
def test_an_uncited_forced_answer_after_an_audit_is_incomplete(people: People,
                                                               cited: list) -> None:
    out = forced(turn(AUDIT), submit("test", cited=cited))
    assert out["status"] == "incomplete"
    assert out["sentences"][0]["text"] == advisor.INCOMPLETE_MESSAGE
    run = stored(out["run_id"])
    assert (run.status, run.error) == ("incomplete", "forced_answer_uncited")
    assert run.final_output is not None and run.final_output["answer_text"] == "test"


@needs_mysql
def test_an_invalid_submit_says_why(people: People) -> None:
    long = submit("x" * 2501, cited=[THEORY])
    out = forced(turn(AUDIT), long)
    assert out["status"] == "incomplete"
    assert stored(out["run_id"]).error == "invalid_submit: answer_text: string_too_long"
    out, model = ask([turn(long), turn(submit())])  # not forced: the model hears it and tries again
    assert out["status"] == "answered" and stored(out["run_id"]).error is None
    assert model.calls[1]["messages"][-1].tool_results[0].result["problems"] == [
        "answer_text: string_too_long"]
    many = submit("x" * 2500, cited=[THEORY] * 20)
    assert forced(turn(AUDIT), many)["status"] == "answered"


@needs_mysql
def test_check_prereqs_returns_the_catalog_text(people: People) -> None:
    out, _ = ask([turn(("check_prereqs", {"code": "cs 577", "term": "1274"})), turn(submit())])
    with Session(get_engine()) as s:
        text_ = s.scalar(text("SELECT requisites_text FROM courses WHERE course_id = '900577'"))
    result = stored(out["run_id"]).tool_calls[0]["result"]
    assert result["catalog_requisites"] == text_ and result["result"] == "not_met"


@needs_mysql
def test_a_cited_forced_answer_is_kept(people: People) -> None:
    out = forced(turn(AUDIT), submit("See.", cited=[THEORY, MADE_UP]))
    assert out["status"] == "answered" and stored(out["run_id"]).error is None


@needs_mysql
@pytest.mark.parametrize("first", [
    turn(("get_course", {"code": "COMP SCI 577"})),
    turn(("run_audit", {"program_slug": "no-such-program"}))])
def test_an_uncited_forced_answer_with_no_audit_is_kept(people: People, first: ChatTurn) -> None:
    assert forced(first, submit("COMP SCI 577 is a theory course."))["status"] == "answered"


@needs_mysql
def test_an_unforced_uncited_answer_is_kept(people: People) -> None:
    out, model = ask([turn(AUDIT), turn(submit("I can't change statuses."))])
    assert model.calls[-1]["force_tool"] is None
    assert out["status"] == "answered"


@pytest.mark.parametrize(("at", "force", "timeout"), [
    (0, None, 20), (46, "submit_answer", 11), (49, "submit_answer", 8),
    (50, "submit_answer", 7)])
@needs_mysql
def test_deadline(people: People, at: float, force: str | None, timeout: float) -> None:
    out, model = ask([turn(submit())], started=0.0, clock=Clock(at))
    assert out["status"] == "answered"
    [call] = model.calls
    assert (call["force_tool"], call["timeout_s"], call["retry"]) == (force, timeout, False)


class SlowModel(MockModel):
    """Each call moves the fake clock forward by the next delay before answering."""

    def __init__(self, script: list, clock: Clock, delays: list[float]):
        super().__init__(script)
        self.clock, self.delays = clock, delays

    def chat(self, **kw: Any) -> ChatTurn:
        self.clock.t += self.delays.pop(0)
        return super().chat(**kw)


def ask_slow(script: list, clock: Clock, delays: list[float]) -> tuple[dict, SlowModel]:
    model = SlowModel(script, clock, delays)

    def sleep(s: float) -> None:
        clock.t += s

    with Session(get_engine()) as s:
        out = advisor.ask(s, user(s), "Am I on track?", model, today=TODAY, started=0.0,
                          clock=clock, sleep=sleep)
    return out, model


@needs_mysql
def test_a_503_is_retried_once_after_two_seconds(people: People) -> None:
    clock = Clock(0)
    out, model = ask_slow([ModelUnavailable("server_error"), turn(submit())], clock, [1, 1])
    assert out["status"] == "answered" and len(model.calls) == 2
    assert clock.t == 4  # 1 s call, 2 s wait, 1 s call


@needs_mysql
def test_a_slow_503_retry_never_passes_the_deadline(people: People) -> None:
    clock = Clock(26)  # 34 s left: a forced-free normal turn with a 20 s timeout
    out, model = ask_slow([ModelUnavailable("server_error"), turn(submit())], clock, [19, 1])
    assert out["status"] == "answered"
    first, second = model.calls
    assert first["timeout_s"] == 20
    assert second["timeout_s"] == 60 - 47 - 3  # re-computed after the 19 s failure and 2 s wait
    assert clock.t <= 60


@needs_mysql
def test_a_timeout_is_retried_once_with_the_same_messages(people: People) -> None:
    clock = Clock(0)
    out, model = ask_slow([ModelUnavailable("timeout"), turn(submit())], clock, [17, 1])
    assert out["status"] == "answered"
    first, second = model.calls
    assert first["messages"] == second["messages"]
    assert second["timeout_s"] == 20  # fresh: 43 s were left
    assert clock.t == 18  # no wait before a timeout retry


@needs_mysql
def test_no_timeout_retry_with_less_than_15_seconds_left(people: People) -> None:
    clock = Clock(30)
    out, model = ask_slow([ModelUnavailable("timeout")], clock, [16])  # 14 s left
    assert out["status"] == "unavailable" and len(model.calls) == 1
    assert stored(out["run_id"]).error.startswith("timeout")


@needs_mysql
def test_two_timeouts_in_a_row_are_unavailable(people: People) -> None:
    clock = Clock(0)
    out, model = ask_slow([ModelUnavailable("timeout"), ModelUnavailable("timeout")], clock,
                          [17, 20])
    assert out["status"] == "unavailable" and len(model.calls) == 2
    assert clock.t <= 60


@needs_mysql
def test_no_retry_when_too_little_time_is_left(people: People) -> None:
    out, model = ask_slow([ModelUnavailable("rate_limited")], Clock(49), [0])
    assert out["status"] == "unavailable" and len(model.calls) == 1


@needs_mysql
def test_a_failing_tool_returns_an_error_and_the_run_goes_on(people: People,
                                                              monkeypatch) -> None:
    def broken(ctx: Any, args: Any) -> Any:
        raise RuntimeError("bug")

    monkeypatch.setitem(tools.TOOLS, "get_record",
                        tools.Tool(tools.NoArgs, broken, "broken for the test"))
    out, _ = ask([turn(("get_record", {})), turn(submit())])
    assert out["status"] == "answered"
    assert out["steps"] == ["Read your record (failed: internal_error)"]


@needs_mysql
def test_an_unexpected_crash_is_stored_as_unavailable(people: People, monkeypatch) -> None:
    def crash(*_: Any) -> Any:
        raise RuntimeError("bug")

    monkeypatch.setattr(advisor, "build_answer", crash)
    out, _ = ask([turn(submit())])
    assert out["status"] == "unavailable"
    run = stored(out["run_id"])
    assert (run.status, run.error) == ("unavailable", "internal: RuntimeError")


@needs_mysql
def test_no_forced_turn_after_56_seconds(people: People) -> None:
    out, model = ask([], started=0.0, clock=Clock(56))
    assert out["status"] == "incomplete" and model.calls == []


@needs_mysql
def test_unavailable_model_is_stored(people: People) -> None:
    out, _ = ask([ModelUnavailable("server_error")] * 2)  # the retry fails too
    assert out["status"] == "unavailable"
    assert out["sentences"][0]["text"] == advisor.UNAVAILABLE_MESSAGE
    run = stored(out["run_id"])
    assert (run.status, run.error) == ("unavailable", "server_error")


@needs_mysql
def test_blocked_reply_has_its_own_message(people: People) -> None:
    out, _ = ask([ModelUnavailable("blocked")])
    assert out["sentences"][0]["text"] == advisor.BLOCKED_MESSAGE


# --- checking the answer --------------------------------------------------------------------


PLAN = {"terms": [{"term": "1274", "codes": ["COMP SCI 577"]},
                  {"term": "1282", "codes": ["COMP SCI 520"]}], "programs": [SLUG]}


@needs_mysql
def test_placeholders_fill_from_their_own_store(people: People) -> None:
    """A simulation that would change the program never leaks into `audit:` placeholders."""
    answer = ("Now: {{audit:illustrative:x}} of {{audit:illustrative:y}}, "
              "{{audit:illustrative:status}}. With the plan: {{plan:illustrative:x}} of "
              "{{plan:illustrative:y}} over {{plan:terms}} terms. Theory is "
              "{{req:illustrative:theory:status}}.")
    out, _ = ask([turn(("run_audit", {"program_slug": SLUG}), ("simulate_plan", PLAN)),
                  turn(submit(answer, draft_plan=PLAN))])
    with Session(get_engine()) as s:
        real = student.audit(s, user(s), SLUG)
        planned, _ = tools.planned_courses(s, [tools.PlanTerm(**t) for t in PLAN["terms"]])
        projected = student.audit(s, user(s), SLUG, planned)
    assert real is not None and projected is not None
    assert real.x_of_y.x != projected.x_of_y.x  # the fixture plan really changes the count
    label = {"satisfied": "Satisfied", "in_progress": "In Progress",
             "needs_review": "Needs Review", "not_yet": "Not Yet"}
    theory = next(n for n in real.requirements if n.id == "theory")
    assert [x["text"] for x in out["sentences"]] == [
        f"Now: {real.x_of_y.x} of {real.x_of_y.y}, {label[real.status]}.",
        f"With the plan: {projected.x_of_y.x} of {projected.x_of_y.y} over 2 terms.",
        f"Theory is {label[theory.status]}."]
    assert all(x["verified"] for x in out["sentences"])


@needs_mysql
def test_a_passing_plan_card_shows_engine_numbers(people: People) -> None:
    out, _ = ask([turn(submit("This plan finishes it.", draft_plan=PLAN))])
    assert out["plan_dropped_reason"] is None
    card = out["plan"]
    with Session(get_engine()) as s:
        planned, _ = tools.planned_courses(s, [tools.PlanTerm(**t) for t in PLAN["terms"]])
        projected = student.audit(s, user(s), SLUG, planned)
    assert projected is not None
    [prog] = card["programs"]
    assert (prog["x"], prog["y"], prog["status"]) == \
        (projected.x_of_y.x, projected.x_of_y.y, projected.status)
    assert [t["term"] for t in card["terms"]] == ["1274", "1282"]


@pytest.mark.parametrize(("plan", "reason"), [
    ({"terms": [{"term": "1274", "codes": ["COMP SCI 999"]}], "programs": [SLUG]},
     "COMP SCI 999 is not a course"),
    ({"terms": [{"term": "1274", "codes": ["COMP SCI 300"]}], "programs": [SLUG]},
     "COMP SCI 300 is not a course"),  # inactive
    ({"terms": [{"term": "1272", "codes": ["COMP SCI 577"]}], "programs": [SLUG]},
     "already started"),
    ({"terms": [{"term": "1276", "codes": ["COMP SCI 577"]},
                {"term": "1274", "codes": ["COMP SCI 520"]}], "programs": [SLUG]},
     "out of order"),
    ({"terms": [{"term": t, "codes": ["COMP SCI 577"]}
                for t in ("1274", "1276", "1282", "1284", "1286", "1292", "1294")],
      "programs": [SLUG]}, "more than 6 terms"),
    ({"terms": [{"term": "1274", "codes": ["COMP SCI 577"] * 9}], "programs": [SLUG]},
     "more than 8 courses"),
    ({"terms": [{"term": "1274", "codes": ["COMP SCI 400"]}], "programs": [SLUG]},
     "already on your record"),
    ({"terms": [{"term": "1274", "codes": ["COMP SCI 577", "cs 577"]}], "programs": [SLUG]},
     "COMP SCI 577 is listed twice"),
    ({"terms": [{"term": "1274", "codes": ["COMP SCI 577"]}], "programs": ["nope"]},
     "not a published program"),
])
@needs_mysql
def test_plan_checks_drop_bad_plans(people: People, plan: dict, reason: str) -> None:
    add(people.a, "900400", "1264")
    out, _ = ask([turn(submit("A plan.", draft_plan=plan))])
    assert out["status"] == "answered" and out["plan"] is None
    assert out["plan_dropped_reason"].startswith(advisor.PLAN_DROPPED)
    assert reason in out["plan_dropped_reason"]


@needs_mysql
def test_simulate_plan_gives_the_reason_a_plan_would_be_dropped(people: People) -> None:
    add(people.a, "900400", "1264")
    plan = {"terms": [{"term": "1274", "codes": ["COMP SCI 400"]}], "programs": [SLUG]}
    out, _ = ask([turn(("simulate_plan", plan)), turn(submit())])
    [call] = stored(out["run_id"]).tool_calls
    assert call["result"] == {"error": "plan_rejected",
                              "reason": "COMP SCI 400 is already on your record"}


@needs_mysql
@pytest.mark.parametrize("grade", ["F", "I"])
def test_a_course_not_passed_can_be_planned_and_saved(people: People, grade: str) -> None:
    assert add(people.a, "900400", "1264", grade=grade).status_code == 201
    plan = {"terms": [{"term": "1274", "codes": ["COMP SCI 400"]}], "programs": [SLUG]}
    out, _ = ask([turn(("simulate_plan", plan)), turn(submit("Again.", draft_plan=plan))])
    assert out["plan"] is not None and out["plan_dropped_reason"] is None
    [course] = out["plan"]["terms"][0]["courses"]
    saved = people.a.post("/api/plans", headers=WEB, json={
        "name": "Again", "programs": [SLUG],
        "entries": [{"course_id": course["course_id"], "term": "1274",
                     "credits": course["credits"]}]})
    assert saved.status_code == 201


@needs_mysql
def test_an_answer_only_about_a_dropped_plan_is_incomplete(people: People) -> None:
    plan = {"terms": [{"term": "1272", "codes": ["COMP SCI 577"]}], "programs": [SLUG]}
    out, _ = ask([turn(submit("It takes {{plan:terms}} terms.", draft_plan=plan))])
    assert out["status"] == "incomplete"
    assert stored(out["run_id"]).error == "only_plan_sentences"


@needs_mysql
def test_repeatable_course_on_the_record_may_be_planned(people: People) -> None:
    add(people.a, "900390", "1264")
    plan = {"terms": [{"term": "1274", "codes": ["COMP SCI 390"]}], "programs": [SLUG]}
    out, _ = ask([turn(submit("Again.", draft_plan=plan))])
    assert out["plan"] is not None


@needs_mysql
def test_citations_use_engine_labels_and_drop_unknown_ones(people: People) -> None:
    cited = [{"program_slug": SLUG, "requirement_id": "theory"},
             {"program_slug": SLUG, "requirement_id": "made_up"}]
    out, _ = ask([turn(("run_audit", {"program_slug": SLUG})), turn(submit("See.", cited=cited))])
    [c] = out["citations"]
    assert c["requirement_id"] == "theory" and c["program_name"] == "Illustrative program"
    assert "projected" not in c["label"]


@needs_mysql
def test_a_run_supports_a_prerequisite_claim_only_after_the_engine_says_met(people: People) -> None:
    claim = submit("You have satisfied the prerequisites for COMP SCI 577.")
    check = ("check_prereqs", {"code": "cs 577", "term": "1274"})
    assert ask([turn(claim)])[0]["sentences"][0]["verified"] is False  # never checked
    assert ask([turn(check), turn(claim)])[0]["sentences"][0]["verified"] is False  # not met
    assert add(people.a, "900400").status_code == 201
    assert ask([turn(check), turn(claim)])[0]["sentences"][0]["verified"] is True


@needs_mysql
def test_a_run_allows_shorthand_only_from_a_checked_courses_catalog_text(people: People) -> None:
    text = submit("COMP SCI 577 lists COMP SCI 367 or 400.")
    check = ("check_prereqs", {"code": "cs 577", "term": "1274"})  # its text: "COMP SCI 400"
    assert ask([turn(text)])[0]["sentences"][0]["verified"] is False
    assert ask([turn(check), turn(text)])[0]["sentences"][0]["verified"] is True


@needs_mysql
def test_steps_are_written_by_code(people: People) -> None:
    out, _ = ask([turn(("run_audit", {"program_slug": SLUG}), ("run_audit", {"program_slug": "x"}),
                       ("check_prereqs", {"code": "cs 577", "term": "1274"})), turn(submit())])
    assert out["steps"] == ["Audited Illustrative program", "Audited x (failed: not_found)",
                            "Checked prerequisites for cs 577 in Spring 2027"]


# --- limits and storage ---------------------------------------------------------------------


@needs_mysql
def test_the_21st_question_in_an_hour_is_refused_without_a_model_call(people: People) -> None:
    with Session(get_engine()) as s:
        u = user(s)
        s.add_all(AdvisorRun(user_id=u.id, question="q", status="answered", model_id="m",
                             prompt_version="p", tool_calls=[],
                             created_at=utcnow() - timedelta(minutes=5)) for _ in range(20))
        s.commit()
    model = MockModel([])
    with Session(get_engine()) as s, pytest.raises(advisor.QuestionRefused) as exc:
        advisor.ask(s, user(s), "Another one?", model, today=TODAY)
    assert exc.value.status == 429 and model.calls == []


@needs_mysql
def test_parallel_questions_stop_at_twenty(people: People) -> None:
    accepted: list[int] = []

    def one() -> None:
        with Session(get_engine()) as s:
            try:
                advisor.start_run(s, user(s), "q", "mock")
                accepted.append(1)
            except advisor.QuestionRefused:
                pass

    threads = [threading.Thread(target=one) for _ in range(25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(accepted) == 20


@needs_mysql
def test_interrupted_runs_become_unavailable(people: People) -> None:
    with Session(get_engine()) as s:
        advisor.start_run(s, user(s), "q", "mock")
        assert advisor.fail_interrupted(s) == 1
        run = s.scalars(select(AdvisorRun)).one()
        assert (run.status, run.error) == ("unavailable", "interrupted")


@needs_mysql
def test_route_refuses_long_questions_and_falls_back_without_a_script(people: People) -> None:
    r = people.a.post("/api/advisor/ask", headers=WEB, json={"question": "x" * 1001})
    assert r.status_code == 422
    r = people.a.post("/api/advisor/ask", headers=WEB, json={"question": "Am I on track?"})
    assert r.status_code == 200 and r.json()["status"] == "unavailable"
    with Session(get_engine()) as s:
        assert s.scalar(select(func.count()).select_from(AdvisorRun)) == 1
    assert people.admin.post("/api/advisor/ask", headers=WEB,
                             json={"question": "Hi"}).status_code == 403
