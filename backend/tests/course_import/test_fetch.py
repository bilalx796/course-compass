"""`fetch` tests (docs/spec.md, Course data import → Import tests). All course data is illustrative
and served by a fake API; no test touches the network."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

from catalog.snapshot import read_snapshot
from course_import.client import FetchError
from course_import.fetch import default_budget, run_fetch

from .fakes import NOW, FakeEnroll, FakeTime, client, courses, data_dir, hit, sized_hits, snapshot

EXPECTED = Path(__file__).parent / "expected_snapshot.json"
TERMS9 = ["1252", "1254", "1256", "1262", "1264", "1266", "1272", "1274", "1276"]


def run(server, d, **kw):
    budget = kw.pop("max_requests", 40)
    return run_fetch(client(server, FakeTime(), max_requests=budget), now=lambda: NOW,
                     data_dir=d, **kw)


def cs240(terms):
    return [hit("911630", t, ["COMP SCI", "MATH"], "240", own=own)
            for t in terms for own in ("COMP SCI",)], \
           [hit("911630", t, ["COMP SCI", "MATH"], "240", own="MATH") for t in terms]


def real_sized() -> dict[str, list[dict]]:
    """Sized like the real subjects: COMP SCI 279 hits (6 pages), MATH 284 (6), STAT 201 (5)."""
    cs_240, math_240 = cs240(TERMS9)
    return {
        "COMP SCI": sized_hits("COMP SCI", 30, TERMS9) + cs_240,
        "MATH": sized_hits("MATH", 30, TERMS9) + math_240 + sized_hits("MATH", 1, TERMS9[:5],
                                                                        start=200),
        "STAT": sized_hits("STAT", 22, TERMS9) + sized_hits("STAT", 1, TERMS9[:3], start=200),
    }


# --- Paging ---------------------------------------------------------------------------------


def test_runaway_server_stops_at_page_21(tmp_path):
    def endless(request, body):
        if body and body.get("filters"):
            page = body["page"]
            hits = [hit(f"9{page:02d}{i:03d}", "1272", ["COMP SCI"], f"{i + 100}")
                    for i in range(50)]
            return httpx.Response(200, json={"found": 10**6, "hits": hits, "success": True})
        return None

    server, d = FakeEnroll(override=endless), data_dir(tmp_path)
    with pytest.raises(FetchError, match="21st page"):
        run(server, d, requested=["COMP SCI"])
    assert sum(1 for m, _, b in server.requests if b and b.get("filters")) == 20
    assert snapshot(d)["courses"] == []  # nothing written


def test_found_is_large_but_pages_are_empty(tmp_path):
    def empty(request, body):
        if body and body.get("filters"):
            return httpx.Response(200, json={"found": 10_000, "hits": [], "success": True})
        return None

    server, d = FakeEnroll(override=empty), data_dir(tmp_path)
    run(server, d, requested=["COMP SCI"])
    assert sum(1 for _, _, b in server.requests if b) == 1


def test_the_same_page_forever_stops_after_page_2(tmp_path):
    page = [hit(f"9100{i:02d}", "1272", ["COMP SCI"], f"{i + 100}") for i in range(50)]

    def same(request, body):
        if body and body.get("filters"):
            return httpx.Response(200, json={"found": 500, "hits": page, "success": True})
        return None

    server, d = FakeEnroll(override=same), data_dir(tmp_path)
    with pytest.raises(FetchError, match="repeats"):
        run(server, d, requested=["COMP SCI"])
    assert sum(1 for _, _, b in server.requests if b) == 2


def test_found_zero(tmp_path):
    server, d = FakeEnroll(), data_dir(tmp_path)
    run(server, d, requested=["COMP SCI"])
    assert len(server.requests) == 2 and snapshot(d)["courses"] == []


# --- Budget and extras ----------------------------------------------------------------------


def test_default_budget():
    assert default_budget(3, 2) == 27
    assert default_budget(3, 50) == 75


def test_budget_exceeded_writes_nothing(tmp_path):
    server, d = FakeEnroll(real_sized()), data_dir(tmp_path)
    with pytest.raises(FetchError, match="budget"):
        run(server, d, max_requests=5)
    assert len(server.requests) == 5 and snapshot(d)["courses"] == []


def test_extra_courses(tmp_path):
    econ = hit("950001", "1274", ["ECON", "STAT"], "310", own="ECON")
    soc = hit("950002", "1274", ["SOC"], "361")
    server = FakeEnroll({}, extra_hits={"ECON 310": [econ, soc], "F&W ECOL 395": []})
    d = data_dir(tmp_path, extras=["ECON 310", "F&W ECOL 395"])
    summary = run(server, d)
    got = courses(d)
    assert set(got) == {"950001"}  # SOC 361 came back in the search but isn't the code asked for
    assert [c["code"] for c in got["950001"]["codes"]] == ["ECON 310", "STAT 310"]
    assert summary.not_found == ["F&W ECOL 395"]

    run(FakeEnroll({}), d, requested=["COMP SCI"])  # a --subjects run leaves extras alone
    assert courses(d)["950001"]["active"] is True
    run(FakeEnroll({}, extra_hits={}), d, allow_shrink=True)  # fetched extras, not found
    assert courses(d)["950001"]["active"] is False


def test_extra_code_in_an_imported_subject_is_rejected_before_any_request(tmp_path):
    server, d = FakeEnroll(), data_dir(tmp_path, extras=["STAT 240"])
    with pytest.raises(FetchError, match="imported subject"):
        run(server, d)
    assert server.requests == []


# --- The full mocked run --------------------------------------------------------------------


def test_full_mocked_run_matches_the_expected_snapshot(tmp_path):
    server, d = FakeEnroll(real_sized()), data_dir(tmp_path)
    summary = run(server, d)
    assert summary.attempts == 18
    text = (d / "snapshot.json").read_text()
    if os.environ.get("UPDATE_EXPECTED_SNAPSHOT"):  # regenerate after an intended change
        EXPECTED.write_text(text)
    assert text == EXPECTED.read_text()


def test_fetch_order_does_not_change_the_snapshot(tmp_path):
    a, b = data_dir(tmp_path, name="a"), data_dir(tmp_path, name="b")
    run(FakeEnroll(real_sized()), a, requested=["COMP SCI", "MATH"])
    run(FakeEnroll(real_sized()), b, requested=["MATH", "COMP SCI"])
    first = json.loads((a / "snapshot.json").read_text())
    second = json.loads((b / "snapshot.json").read_text())
    assert first["courses"] == second["courses"]


def test_duplicates_across_terms_and_cross_listing(tmp_path):
    hits = [hit("911630", t, ["COMP SCI", "MATH"], "240", title=f"Title {t}")
            for t in ("1264", "1276", "1272")]
    d = data_dir(tmp_path)
    run(FakeEnroll({"COMP SCI": hits}), d, requested=["COMP SCI"])
    c = courses(d)["911630"]
    assert (c["title"], c["source_term"]) == ("Title 1276", "1276")
    assert [(x["code"], x["is_primary"]) for x in c["codes"]] == [("COMP SCI 240", True),
                                                                   ("MATH 240", False)]


def test_partial_equals_full_for_a_cross_listed_course(tmp_path):
    cs, math = cs240(["1272"])
    full, part = data_dir(tmp_path, name="full"), data_dir(tmp_path, name="part")
    run(FakeEnroll({"COMP SCI": cs, "MATH": math}), full, requested=["COMP SCI", "MATH"])
    run(FakeEnroll({"MATH": math}), part, requested=["MATH"])
    assert courses(full)["911630"] == courses(part)["911630"]


def test_partial_fetch_leaves_other_subjects_alone(tmp_path):
    cs, math = cs240(["1272"])
    stat = sized_hits("STAT", 3, ["1272"])
    d = data_dir(tmp_path)
    run(FakeEnroll({"COMP SCI": cs, "MATH": math, "STAT": stat}), d)
    before = courses(d)
    run(FakeEnroll({"COMP SCI": []}), d, requested=["COMP SCI"])  # 240 missing, MATH not fetched
    after = courses(d)
    assert after["911630"] == before["911630"]
    assert all(after[k] == before[k] for k in before if k.startswith("93"))


def test_untracked_cross_list_and_disappearing_courses_become_inactive(tmp_path):
    ece = hit("910252", "1272", ["COMP SCI", "E C E"], "252")
    gone = hit("910300", "1272", ["COMP SCI"], "300")
    keep = sized_hits("COMP SCI", 10, ["1272"])
    d = data_dir(tmp_path)
    run(FakeEnroll({"COMP SCI": [ece, gone, *keep]}), d)
    summary = run(FakeEnroll({"COMP SCI": keep}), d)
    got = courses(d)
    assert got["910252"]["active"] is False and got["910300"]["active"] is False
    assert summary.deactivated["COMP SCI"] == 2


def test_shrink_guard(tmp_path):
    d = data_dir(tmp_path)
    run(FakeEnroll({"COMP SCI": sized_hits("COMP SCI", 100, ["1272"])}), d)
    smaller = FakeEnroll({"COMP SCI": sized_hits("COMP SCI", 70, ["1272"])})
    with pytest.raises(FetchError, match="allow-shrink"):
        run(smaller, d)
    assert sum(c["active"] for c in courses(d).values()) == 100  # unchanged
    run(FakeEnroll({"COMP SCI": sized_hits("COMP SCI", 70, ["1272"])}), d, allow_shrink=True)
    assert sum(c["active"] for c in courses(d).values()) == 70


def test_duplicate_code_newer_course_wins(tmp_path):
    old = hit("910577", "1264", ["COMP SCI"], "577")
    new = hit("920577", "1276", ["COMP SCI"], "577")
    d = data_dir(tmp_path)
    summary = run(FakeEnroll({"COMP SCI": [old, new]}), d)
    got = courses(d)
    assert (got["910577"]["active"], got["920577"]["active"]) == (False, True)
    assert summary.superseded and "910577" in summary.superseded[0]


def test_duplicate_code_same_term_stops_and_names_both(tmp_path):
    a = hit("910577", "1276", ["COMP SCI"], "577")
    b = hit("920577", "1276", ["COMP SCI"], "577")
    with pytest.raises(FetchError, match="910577 and 920577"):
        run(FakeEnroll({"COMP SCI": [a, b]}), data_dir(tmp_path))


# --- Hit checks and cleaning ----------------------------------------------------------------


def test_hit_checks_match_validation(tmp_path):
    good = sized_hits("COMP SCI", 100, ["1272"])
    odd = [
        hit("910900", "1272", ["COMP SCI"], "900", minimumCredits=0, maximumCredits=1),
        hit("910901", "1272", ["COMP SCI"], "901", minimumCredits=-1),
        hit("910902", "1272", ["COMP SCI"], "902", maximumCredits=1.25),
        hit("910903", "1272", ["COMP SCI"], "903", maximumCredits=True),
        hit("910904", "1273", ["COMP SCI"], "904"),
        hit("910905", "1272", ["COMP SCI"], "905", lastTaught="0000"),
    ]
    d = data_dir(tmp_path)
    summary = run(FakeEnroll({"COMP SCI": good + odd}), d)
    got = courses(d)
    assert "910900" in got and got["910905"]["last_taught_term"] is None
    assert not {"910901", "910902", "910903", "910904"} & set(got)
    assert sum(summary.skipped.values()) == 4
    read_snapshot(d / "snapshot.json", "enroll")  # always passes validation


def test_too_many_bad_rows_stop_the_run(tmp_path):
    good = sized_hits("COMP SCI", 94, ["1272"])
    bad = [hit(f"9109{i:02d}", "1272", ["COMP SCI"], f"9{i:02d}", title="") for i in range(6)]
    with pytest.raises(FetchError, match="6 of 100"):
        run(FakeEnroll({"COMP SCI": good + bad}), data_dir(tmp_path))


def test_text_cleaning(tmp_path):
    h = hit("910400", "1272", ["COMP SCI"], "400",
            title="Programming <b>III</b> &amp; more", description="x" * 5000,
            typicallyOffered="Not Applicable", instructorProvidedContent="Instructor notes",
            enrollmentPrerequisites="MATH&nbsp;221<br>or  consent")
    d = data_dir(tmp_path)
    summary = run(FakeEnroll({"COMP SCI": [h]}), d)
    c = courses(d)["910400"]
    assert c["title"] == "Programming III & more"
    assert len(c["description"]) == 4000 and c["description"].endswith("…")
    assert c["requisites_text"] == "MATH 221 or consent"
    assert c["typically_offered"] is None
    assert "Instructor notes" not in (d / "snapshot.json").read_text()
    assert summary.truncated["description"] == 1
