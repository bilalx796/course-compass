"""`fetch --source guide` (docs/spec.md, Course data import → Guide source; Import tests, the
"Guide" and "Source switch" rows).

ILLUSTRATIVE ONLY: the pages copy the Guide's markup (observed 2026-11-30, including its
non-breaking and zero-width spaces), but every course is made up: titles say ILLUSTRATIVE.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from course_import.client import FetchError, UWClient
from course_import.guide import default_budget, run_guide_fetch

from .fakes import NOW, FakeTime, courses, data_dir, snapshot

NBSP, ZW = " ", "​"
INDEX_LINKS = {"COMP SCI": ("Computer Sciences", "comp_sci"), "MATH": ("Mathematics", "math"),
               "STAT": ("Statistics", "stat"), "E C E": ("Electrical and Computer Engineering",
                                                         "e_c_e"),
               "SOC": ("Sociology (Social Science)", "soc")}


def block(code_line: str, title: str = "ILLUSTRATIVE COURSE", credits: str = "3 credits.",
          desc: str = "Illustrative description.", **extras: str) -> str:
    """One `div.courseblock` as the Guide writes it. Designation lines are joined with <br/>."""
    shown = code_line.replace(" ", NBSP).replace("/", "/" + ZW)
    rows = "".join(
        f'<p class="courseblockextra noindent clearfix"><span class="cbextra=label"><strong>'
        f'<span class="cbextra-label"><strong>{label}: </strong></span></strong></span>'
        f'<span class="cbextra-data">{value}</span></p>'
        for label, value in {"Requisites": "None", "Repeatable for Credit": "No",
                             "Last Taught": "Fall 2026", **{k.replace("_", " "): v
                                                            for k, v in extras.items()}}.items())
    return (f'<div class="courseblock">\n<p class="courseblocktitle noindent"><strong>'
            f'<span class="courseblockcode">{shown}</span> — {title}</strong></p>\n'
            f'<p class="courseblockcredits">{credits}</p>\n'
            f'<p class="courseblockdesc noindent">\n{desc}<br/>\n</p>\n'
            f'<div class="cb-extras">{rows}</div></div>')


def page(*blocks: str) -> str:
    return f"<html><body><div class='sc_sccoursedescs'>{''.join(blocks)}</div></body></html>"


def index(links: dict[str, tuple[str, str]] = INDEX_LINKS) -> str:
    items = "".join(f'<li><a href="/courses/{slug}/">{name} ({short})</a></li>'
                    for short, (name, slug) in links.items())
    return f'<html><body><a href="/courses/">All</a><ul>{items}</ul></body></html>'


DESIGNATION = ("Core GenEd - Mathematics &amp; Quantitative Reasoning<br/> Breadth - Natural "
               "Science<br/> Level - Intermediate<br/> L&amp;S Credit - L&amp;S Liberal Arts "
               "and Science")
PAGES = {
    "comp_sci": page(block("COMP SCI 200", credits="1-3 credits."),
                     block("COMP SCI/MATH 240", Course_Designation=DESIGNATION,
                           Requisites="MATH 217 or 221"),
                     block("COMP SCI/E C E 252", Last_Taught="Spring 2026")),
    "math": page(block("MATH 96", credits="1 credit.",
                       Repeatable_for_Credit="Yes, unlimited number of completions",
                       Requisites=f'(<a href="#">MATH/{ZW}COMP SCI 240</a> or 221)'),
                 block("MATH/COMP SCI 240", title="ILLUSTRATIVE OTHER TITLE")),
    "stat": page(block("STAT 240", credits="4 credits.", Last_Taught="Summer 2026")),
}


class FakeGuide:
    def __init__(self, pages: dict[str, str] | None = None, index_html: str | None = None,
                 override: Callable[[httpx.Request], httpx.Response | None] | None = None):
        self.pages = PAGES if pages is None else pages
        self.index_html = index() if index_html is None else index_html
        self.override = override
        self.requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.url.path)
        if self.override and (r := self.override(request)) is not None:
            return r
        path = request.url.path
        html_type = {"content-type": "text/html; charset=UTF-8"}
        if path == "/courses/":
            return httpx.Response(200, text=self.index_html, headers=html_type)
        slug = path.strip("/").split("/")[-1]
        if slug in self.pages:
            return httpx.Response(200, text=self.pages[slug], headers=html_type)
        return httpx.Response(404)


def guide_client(server: FakeGuide, max_requests: int = 12) -> UWClient:
    time = FakeTime()
    return UWClient(transport=httpx.MockTransport(server.handler), max_requests=max_requests,
                    clock=time.clock, sleep=time.sleep, now=lambda: NOW, cache_dir=None)


def run(d: Path, server: FakeGuide | None = None, **kw: Any) -> tuple[Any, FakeGuide, UWClient]:
    server = server or FakeGuide()
    c = guide_client(server)
    summary = run_guide_fetch(c, now=lambda: NOW, data_dir=d, **kw)
    return summary, server, c


# --- full run -------------------------------------------------------------------------------


def test_full_mocked_run(tmp_path: Path) -> None:
    d = data_dir(tmp_path)
    summary, server, c = run(d)
    assert c.attempts == 4 and default_budget(1 + 3) == 12
    assert server.requests == ["/courses/", "/courses/comp_sci/", "/courses/math/",
                               "/courses/stat/"]
    snap = snapshot(d)
    assert snap["source"] == "guide"
    assert set(snap["subjects"]) == {"COMP SCI", "MATH", "STAT"}
    got = courses(d)
    assert sorted(got) == ["guide:COMP SCI 200", "guide:COMP SCI 240", "guide:COMP SCI 252",
                           "guide:MATH 96", "guide:STAT 240"]
    assert got["guide:COMP SCI 240"] == {
        "course_id": "guide:COMP SCI 240",
        "codes": [{"code": "COMP SCI 240", "subject_short": "COMP SCI", "catalog_number": "240",
                   "is_primary": True},
                  {"code": "MATH 240", "subject_short": "MATH", "catalog_number": "240",
                   "is_primary": False}],
        "title": "ILLUSTRATIVE COURSE", "credits_min": 3, "credits_max": 3,
        "description": "Illustrative description.", "requisites_text": "MATH 217 or 221",
        "typically_offered": None,
        "breadths": [{"code": "Natural Science", "label": "Natural Science"}],
        "level": {"code": "Intermediate", "label": "Intermediate"},
        "gen_ed": {"code": "Mathematics & Quantitative Reasoning",
                   "label": "Mathematics & Quantitative Reasoning"},
        "ls_credit": {"code": "L&S Liberal Arts and Science",
                      "label": "L&S Liberal Arts and Science"},
        "repeatable": False, "last_taught_term": "1272", "source_term": None, "active": True,
        "fetched_at": "2026-11-20T18:04:11Z"}
    assert summary.added["COMP SCI"] == 3


def test_cross_listing_comes_from_the_primary_subjects_page(tmp_path: Path) -> None:
    d = data_dir(tmp_path)
    run(d)
    # The MATH page's entry has another title; the COMP SCI page (the primary's) wins.
    assert courses(d)["guide:COMP SCI 240"]["title"] == "ILLUSTRATIVE COURSE"
    run(d2 := data_dir(tmp_path, name="math_only"), requested=["MATH"])
    assert courses(d2)["guide:COMP SCI 240"]["title"] == "ILLUSTRATIVE OTHER TITLE"


def test_guide_fields(tmp_path: Path) -> None:
    d = data_dir(tmp_path)
    run(d)
    got = courses(d)
    assert (got["guide:COMP SCI 200"]["credits_min"], got["guide:COMP SCI 200"]["credits_max"]) \
        == (1, 3)
    assert (got["guide:MATH 96"]["credits_min"], got["guide:MATH 96"]["credits_max"]) == (1, 1)
    assert got["guide:MATH 96"]["repeatable"] is True
    assert got["guide:MATH 96"]["requisites_text"] == "(MATH/COMP SCI 240 or 221)"
    assert got["guide:COMP SCI 200"]["requisites_text"] is None  # "None"
    assert got["guide:COMP SCI 252"]["last_taught_term"] == "1264"  # Spring 2026
    assert got["guide:STAT 240"]["last_taught_term"] == "1266"  # Summer 2026
    assert [c["code"] for c in got["guide:COMP SCI 252"]["codes"]] == ["COMP SCI 252",
                                                                     "E C E 252"]


def test_en_dash_credits_missing_last_taught_and_bad_credits(tmp_path: Path) -> None:
    good = [block(f"COMP SCI {300 + i}") for i in range(30)]
    pages = {**PAGES, "comp_sci": page(
        block("COMP SCI 1", credits="1–3 credits."),
        block("COMP SCI 2", Last_Taught="sometime"),
        block("COMP SCI 3", credits="three credits"), *good)}
    d = data_dir(tmp_path)
    summary, _, _ = run(d, FakeGuide(pages))
    got = courses(d)
    assert (got["guide:COMP SCI 1"]["credits_min"], got["guide:COMP SCI 1"]["credits_max"]) == \
        (1, 3)
    assert got["guide:COMP SCI 2"]["last_taught_term"] is None
    assert "guide:COMP SCI 3" not in got
    assert summary.skipped["credits not parsable"] == 1


# --- page checks ----------------------------------------------------------------------------


def test_a_page_with_no_entries_stops_the_run(tmp_path: Path) -> None:
    d = data_dir(tmp_path)
    with pytest.raises(FetchError, match="no course entries"):
        run(d, FakeGuide({**PAGES, "math": page()}))
    assert snapshot(d)["courses"] == []


def test_six_bad_entries_out_of_a_hundred_stop_the_run(tmp_path: Path) -> None:
    blocks = [block(f"COMP SCI {100 + i}") for i in range(94)] + \
        [block(f"COMP SCI {500 + i}", credits="some credits") for i in range(6)]
    with pytest.raises(FetchError, match="6 of 100 entries"):
        run(data_dir(tmp_path), FakeGuide({**PAGES, "comp_sci": page(*blocks)}))


def test_index_name_mismatch_stops_before_any_subject_page(tmp_path: Path) -> None:
    links = {**INDEX_LINKS, "MATH": ("Mathematical Things", "math")}
    server = FakeGuide(index_html=index(links))
    with pytest.raises(FetchError, match="Guide index: MATH"):
        run(data_dir(tmp_path), server)
    assert server.requests == ["/courses/"]


def test_a_json_body_stops_the_run(tmp_path: Path) -> None:
    def as_json(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(200, json={"hits": []}) if "math" in request.url.path else None

    with pytest.raises(FetchError, match="not an HTML page"):
        run(data_dir(tmp_path), FakeGuide(override=as_json))


# --- extras ---------------------------------------------------------------------------------


def test_extras(tmp_path: Path) -> None:
    pages = {**PAGES, "soc": page(block("SOC 361"), block("SOC 999"))}
    d = data_dir(tmp_path, extras=["SOC 361", "SOC 500", "HIST 101"])
    summary, server, _ = run(d, FakeGuide(pages))
    assert "guide:SOC 361" in courses(d) and "guide:SOC 999" not in courses(d)
    assert sorted(summary.not_found) == ["HIST 101", "SOC 500"]
    assert server.requests.count("/courses/soc/") == 1


# --- merging --------------------------------------------------------------------------------


def test_a_guide_run_over_an_enroll_snapshot_starts_empty(tmp_path: Path) -> None:
    d = data_dir(tmp_path)
    old = {"schema_version": 1, "source": "enroll", "fetched_at": None, "subjects": {},
           "courses": [{"course_id": "900001", "codes": [
               {"code": "COMP SCI 999", "subject_short": "COMP SCI", "catalog_number": "999",
                "is_primary": True}], "title": "Illustrative", "credits_min": 3,
               "credits_max": 3}]}
    (d / "snapshot.json").write_text(json.dumps(old))
    run(d)
    assert snapshot(d)["source"] == "guide"
    assert "900001" not in courses(d)


def test_a_new_primary_code(tmp_path: Path) -> None:
    old_pages = {**PAGES, "math": page(block("MATH 96"), block("MATH 300"),
                                       block("MATH/COMP SCI 240"))}
    new_pages = {**PAGES, "comp_sci": page(block("COMP SCI 200"), block("COMP SCI/MATH 240"),
                                           block("COMP SCI/MATH 300"))}
    full = data_dir(tmp_path, name="full")
    run(full, FakeGuide(old_pages))
    run(full, FakeGuide(new_pages))
    got = courses(full)
    assert got["guide:MATH 300"]["active"] is False
    assert got["guide:COMP SCI 300"]["active"] is True

    partial = data_dir(tmp_path, name="partial")
    run(partial, FakeGuide(old_pages))
    with pytest.raises(FetchError, match="re-run a full fetch"):
        run(partial, FakeGuide(new_pages), requested=["COMP SCI"])
