"""`load` and the course lookups against MySQL (docs/spec.md, Course data import → Loading into
MySQL, Code lookup, Advisor tools; Import tests). Course data is illustrative."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from alembic import command
from app.courses import get_course, lookup_code, lookup_codes, search_courses
from app.db import db_ping, get_engine
from course_import.load import LoadError, run_load

from .fakes import NOW, data_dir
from .test_catalog import good_course, snap

pytestmark = pytest.mark.skipif(not os.environ.get("MYSQL_HOST"),
                                reason="needs MySQL (set MYSQL_HOST)")


@pytest.fixture(scope="module")
def migrated() -> None:
    deadline = time.monotonic() + 90
    while not db_ping():
        if time.monotonic() > deadline:
            pytest.fail("MySQL did not answer within 90 s")
        time.sleep(2)
    backend = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(cfg, "head")


@pytest.fixture
def db(migrated: None) -> Iterator[None]:
    def wipe() -> None:
        with get_engine().begin() as c:
            for t in ("plan_entries", "record_entries", "course_codes", "courses"):
                c.execute(text(f"DELETE FROM {t}"))
    wipe()
    yield
    wipe()


def write(d: Path, *courses: dict, manual: tuple[dict, ...] = ()) -> None:
    (d / "snapshot.json").write_text(json.dumps(snap(*courses)))
    (d / "manual_courses.json").write_text(json.dumps(snap(*manual, source="manual")))


def rows() -> dict[str, tuple]:
    with get_engine().connect() as c:
        courses = {r[0]: r for r in c.execute(text(
            "SELECT course_id, active, title, imported_at FROM courses"))}
        codes = c.execute(text("SELECT course_id, code FROM course_codes")).all()
    return {cid: (*r[1:], sorted(code for i, code in codes if i == cid))
            for cid, r in courses.items()}


# --- load -----------------------------------------------------------------------------------


def test_load_twice_reports_nothing_updated(db, tmp_path):
    d = data_dir(tmp_path)
    write(d, good_course(), good_course("900002", "MATH 340"),
          manual=(good_course("manual:STAT 999", "STAT 999", source_term=None),))
    first = run_load(get_engine(), d, now=NOW)
    second = run_load(get_engine(), d, now=NOW)
    assert (first.added, second.added, second.updated) == (3, 0, 0)


def test_load_never_deletes_and_reactivates(db, tmp_path):
    d = data_dir(tmp_path)
    write(d, good_course(), good_course("900002", "MATH 340"))
    run_load(get_engine(), d, now=NOW)
    write(d, good_course())  # 900002 is now in neither file
    s = run_load(get_engine(), d, now=NOW)
    assert s.deactivated == 1
    assert rows()["900002"][0] == 0 and rows()["900002"][3] == ["MATH 340"]  # row and codes stay
    write(d, good_course(), good_course("900002", "MATH 340"))
    assert run_load(get_engine(), d, now=NOW).reactivated == 1
    assert rows()["900002"][0] == 1


def test_load_replaces_codes(db, tmp_path):
    d = data_dir(tmp_path)
    write(d, good_course())
    run_load(get_engine(), d, now=NOW)
    two = good_course()
    two["codes"].append({"code": "MATH 400", "subject_short": "MATH", "catalog_number": "400",
                         "is_primary": False})
    write(d, two)
    run_load(get_engine(), d, now=NOW)
    assert rows()["900001"][3] == ["COMP SCI 400", "MATH 400"]


def test_load_rejects_a_code_active_in_both_files(db, tmp_path):
    d = data_dir(tmp_path)
    write(d, good_course(), manual=(good_course("manual:COMP SCI 400", source_term=None),))
    with pytest.raises(LoadError, match="COMP SCI 400"):
        run_load(get_engine(), d, now=NOW)
    assert rows() == {}


def test_load_rejects_an_invalid_snapshot(db, tmp_path):
    d = data_dir(tmp_path)
    write(d, good_course(credits_min=5))
    with pytest.raises(ValueError):
        run_load(get_engine(), d, now=NOW)
    assert rows() == {}


def test_load_is_all_or_nothing(db, tmp_path, monkeypatch):
    d = data_dir(tmp_path)
    write(d, good_course())
    run_load(get_engine(), d, now=NOW)
    before = rows()
    write(d, good_course(title="Changed"), good_course("900002", "MATH 340"))
    import course_import.load as load

    real = load._values
    seen = []

    def second_fails(course, source):  # MySQL refuses a 300-character title (VARCHAR(200))
        seen.append(course.course_id)
        values = real(course, source)
        return {**values, "title": "x" * 300} if len(seen) > 1 else values

    monkeypatch.setattr(load, "_values", second_fails)
    with pytest.raises(Exception, match="(?i)too long"):
        run_load(get_engine(), d, now=NOW)
    assert rows() == before  # the first course's change was rolled back too


def test_manual_imported_at_changes_only_with_its_values(db, tmp_path):
    from datetime import timedelta

    d = data_dir(tmp_path)
    m = good_course("manual:STAT 999", "STAT 999", source_term=None)
    write(d, manual=(m,))
    run_load(get_engine(), d, now=NOW)
    stamp = rows()["manual:STAT 999"][2]
    run_load(get_engine(), d, now=NOW + timedelta(days=1))
    assert rows()["manual:STAT 999"][2] == stamp
    write(d, manual=({**m, "title": "Renamed"},))
    run_load(get_engine(), d, now=NOW + timedelta(days=2))
    assert rows()["manual:STAT 999"][2] > stamp


# --- lookups --------------------------------------------------------------------------------


def _load(tmp_path, *courses):
    d = data_dir(tmp_path)
    write(d, *courses)
    run_load(get_engine(), d, now=NOW)


def test_lookup_codes_active_first_and_lookup_code_active_only(db, tmp_path):
    _load(tmp_path, good_course("900577", "COMP SCI 577", active=False, source_term="1256"),
          good_course("910577", "COMP SCI 577", source_term="1276"))
    with Session(get_engine()) as s:
        assert [c.course_id for c in lookup_codes(s, "COMP SCI 577")] == ["910577", "900577"]
        assert lookup_code(s, "COMP SCI 577").course_id == "910577"
        assert lookup_code(s, "COMP SCI 999") is None


def test_search_recency_cutoff_and_literal_percent(db, tmp_path):
    _load(tmp_path,
          good_course("900001", "COMP SCI 401", title="Old enough", last_taught_term="1232",
                      source_term="1232"),
          good_course("900002", "COMP SCI 402", title="Too old", last_taught_term="1222",
                      source_term="1222"),
          good_course("900003", "COMP SCI 403", title="Brand new", last_taught_term=None,
                      source_term="1282"),
          good_course("900004", "COMP SCI 404", title="Grading 50% projects",
                      last_taught_term="1272"),
          good_course("900005", "COMP SCI 405", title="Grading 50 projects",
                      last_taught_term="1272"))
    today = date(2026, 11, 19)
    with Session(get_engine()) as s:
        found = {h.course_id for h in search_courses(s, "comp sci 40", today=today)}
        assert found == {"900001", "900003", "900004", "900005"}
        assert [h.course_id for h in search_courses(s, "50%", today=today)] == ["900004"]
        picker = {h.course_id for h in search_courses(s, "comp sci 40", today=today,
                                                       mode="picker")}
        assert "900002" in picker  # the record picker has no cutoff


def test_search_ranks_code_matches_first(db, tmp_path):
    _load(tmp_path, good_course("900001", "COMP SCI 577", title="Algorithms"),
          good_course("900002", "COMP SCI 540", title="Intro", description="Uses COMP SCI 577"),
          good_course("900003", "MATH 577", title="Something COMP SCI 577 related"))
    with Session(get_engine()) as s:
        hits = search_courses(s, "cs577", today=date(2026, 11, 19))
        assert [h.course_id for h in hits] == ["900001", "900003", "900002"]
        assert hits[0].credits == "3" and hits[0].code == "COMP SCI 577"


def test_get_course_finds_inactive_courses(db, tmp_path):
    _load(tmp_path, good_course("900577", "COMP SCI 577", active=False,
                                requisites_text="COMP SCI 240"))
    with Session(get_engine()) as s:
        c = get_course(s, "cs 577")
        assert c["active"] is False and c["note"] == "not in the current catalog"
        assert c["requisites_note"] == "catalog text — not checked by the engine"
        assert c["last_taught"] == "Fall 2026"
        assert get_course(s, "nope") == {"error": "not_found"}


def test_a_guide_snapshot_loads_and_a_course_with_no_last_taught_is_not_recent(db, tmp_path):
    """Guide recency (docs/spec.md, Import tests): null last_taught and source_term → left out
    of advisor search, still found by the picker. Illustrative courses."""
    d = data_dir(tmp_path)
    (d / "snapshot.json").write_text(json.dumps(snap(
        good_course("guide:COMP SCI 401", "COMP SCI 401", last_taught_term="1272",
                    source_term=None),
        good_course("guide:COMP SCI 402", "COMP SCI 402", last_taught_term=None,
                    source_term=None),
        source="guide")))
    run_load(get_engine(), d, now=NOW)
    today = date(2026, 11, 30)
    with Session(get_engine()) as s:
        assert lookup_code(s, "COMP SCI 402").source == "guide"
        found = {h.course_id for h in search_courses(s, "comp sci 40", today=today)}
        assert found == {"guide:COMP SCI 401"}
        picker = {h.course_id for h in search_courses(s, "comp sci 40", today=today,
                                                       mode="picker")}
        assert picker == {"guide:COMP SCI 401", "guide:COMP SCI 402"}
