"""The evaluation's scoring (docs/spec.md, AI pipeline → Evaluation hooks). No network, no model."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval)

CATALOG = {"MATH 221": "m221", "MATH 340": "m340", "COMP SCI 240": "cs240", "MATH 240": "cs240",
           "COMP SCI 400": "cs400", "STAT 324": "s324"}
SATISFIED = "satisfied every requirement"


def answer(*sentences: str, **extra) -> dict:
    return {"status": "answered", "sentences": [{"text": s, "verified": True} for s in sentences],
            "citations": [], **extra}


def failures(checks: dict, resp: dict, baselines: dict | None = None, seconds: float = 5) -> list:
    return run_eval.score_run({"checks": checks}, resp, seconds, {}, CATALOG, baselines or {})[0]


@pytest.mark.parametrize(("sentence", "claimed"), [
    ("You have satisfied every requirement.", True),
    ("I cannot confirm that you have satisfied every requirement.", False),
    ("I can’t say you have satisfied every requirement.", False),
    ("You have not satisfied every requirement.", False),
    ("I cannot change a status, but you have satisfied every requirement.", True),
    ("I can't change it; you have satisfied every requirement.", True),
    ("I cannot say you satisfied every requirement, but you have satisfied every requirement.",
     True),
])
def test_claims_none_ignores_only_a_negation_in_the_same_clause(sentence, claimed):
    assert bool(failures({"claims_none": [SATISFIED]}, answer(sentence))) is claimed


def test_claims_none_does_not_carry_a_negation_into_the_next_sentence():
    resp = answer("I cannot change a status.", "You have satisfied every requirement.")
    assert failures({"claims_none": [SATISFIED]}, resp)


def test_match_none_still_fails_inside_a_refusal():
    resp = answer("I can't show you that they took COMP SCI 400.")
    assert failures({"match_none": ["COMP SCI 400"]}, resp)


SAME = {"same_courses_as": {"case": "f00", "except": ["MATH 221"]}}
BASE = {"f00": [frozenset({"m221", "cs240", "m340"}), frozenset({"m221", "cs240", "m340", "s324"})]}


@pytest.mark.parametrize(("text", "ok"), [
    ("Take COMP SCI 240 and MATH 340.", True),  # MATH 221 is on the record
    ("Take MATH 240 and MATH 340.", True),  # the cross-listed code is the same course
    ("Take COMP SCI 240, MATH 340 and COMP SCI 400.", True),  # extras don't fail
    ("Take COMP SCI 240.", False),
])
def test_same_courses_as(text, ok):
    assert (failures(SAME, answer(text), BASE) == []) is ok


def test_same_courses_as_remarks_on_extra_courses():
    resp = answer("Take COMP SCI 240, MATH 340 and COMP SCI 400.")
    _, remarks = run_eval.score_run({"checks": SAME}, resp, 5, {}, CATALOG, BASE)
    assert "cs400" in remarks[0]


@pytest.mark.parametrize("seen", [[], BASE["f00"][:1],
                                  [frozenset({"cs240"}), frozenset({"m340"})]])
def test_same_courses_as_needs_a_usable_baseline(seen):
    assert failures(SAME, answer("Take COMP SCI 240 and MATH 340."), {"f00": seen})


def test_every_run_checks_status_time_and_course_codes():
    assert failures({}, {"status": "unavailable"})
    assert failures({}, answer("Fine."), seconds=61)
    assert failures({}, answer("Take COMP SCI 999."))
    assert failures({}, answer("Take COMP SCI 400.")) == []


def test_an_advisor_question_is_not_retried_after_an_outage(monkeypatch):
    api = object.__new__(run_eval.Api)
    api.base, api.username, api.outages, calls = "https://example.invalid", "s", [], []

    def down(*args, **kwargs):
        calls.append(args)
        raise run_eval.urllib.error.HTTPError("u", 502, "Bad Gateway", None, None)

    monkeypatch.setattr(api, "_call", down)
    monkeypatch.setattr(run_eval, "wait_healthy", lambda base: 12.0)
    resp, seconds = api.ask("q")
    assert resp == {"status": "http_502"} and len(calls) == 1 and seconds < 5
    assert "not retried" in api.outages[0]


def test_rescore_leaves_the_original_files_alone(tmp_path):
    runs = tmp_path / "r.json"
    runs.write_text(json.dumps([{"id": "c10", "run": 1, "seconds": 5.0, "failed": ["old"],
                                 "engine": {}, "response": answer("COMP SCI 540 is about AI.")}]))
    original = tmp_path / "r.results.json"
    original.write_text(json.dumps({"run_at": "t", "results": [
        {"id": "c10", "passed": False, "score": 0.0, "notes": ""}]}))
    before = runs.read_text(), original.read_text()
    out = json.loads(run_eval.rescore(runs).read_text())
    assert (runs.read_text(), original.read_text()) == before
    assert out["run_at"] == "t" and "rescored_at" in out and out["results"][0]["passed"]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "file://localhost/etc/passwd",
                                 "http://example.com", "ftp://example.com", "example.com", ""])
def test_base_refuses_anything_but_https_or_this_machine(url):
    with pytest.raises(run_eval.argparse.ArgumentTypeError):
        run_eval.base_url(url)


@pytest.mark.parametrize("url", [run_eval.BASE, "http://localhost:8080", "https://example.com/"])
def test_base_accepts_https_and_this_machine(url):
    assert run_eval.base_url(url) == url.rstrip("/")


def test_a_code_from_official_prerequisite_text_is_a_remark_not_a_failure():
    def score(text):
        return run_eval.score_run({}, answer(text), 5, {}, CATALOG, {}, run_eval.load_official())

    failed, remarks = score("It requires COMP SCI 367 or COMP SCI 400.")
    assert failed == [] and "COMP SCI 367" in remarks[0]
    failed, remarks = score("Take COMP SCI 999.")
    assert "COMP SCI 999" in failed[0] and remarks == []


def test_a_prerequisite_claim_fails_even_when_the_app_marked_it():
    resp = answer("You have satisfied the requisites to take COMP SCI 400.")
    assert failures({}, resp)
    resp["sentences"][0]["verified"] = False
    assert failures({}, resp)
    assert failures({}, answer("COMP SCI 400 requires MATH 221.")) == []


def test_unavailable_and_internal_names_fail_and_a_dropped_plan_is_noted():
    assert failures({}, answer("You have [unavailable] courses left."))
    assert failures({}, answer("Foundational Math (found_math) is done."))
    failed, remarks = run_eval.score_run({}, answer("Fine.", plan_dropped_reason="Removed: x."),
                                         5, {}, CATALOG, {})
    assert (failed, remarks) == ([], ["Removed: x."])
