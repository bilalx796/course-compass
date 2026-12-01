"""`fetch --source guide`: course data from guide.wisc.edu (docs/spec.md, Course data import →
Guide source). Replaces enroll steps 2–4; steps 5–8 are `fetch.merge_and_write`.

The Guide gives no course id, so a course is `guide:<primary code>`. The HTML is untrusted: every
value goes through the same cleaning and length caps as the enroll API's, and a page whose entries
mostly fail the checks stops the run.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from catalog import DATA_DIR
from catalog.codes import CODE_PATTERN, normalize_code
from catalog.snapshot import Course
from catalog.terms import make_term
from course_import.client import FetchError, UWClient, iso
from course_import.fetch import SKIP_LIMIT, Summary, capped, merge_and_write, plan

BASE = "https://guide.wisc.edu"
INDEX = f"{BASE}/courses/"
_LINK = re.compile(r"^/courses/([a-z0-9_]+)/$")
_SHORT = re.compile(r"\(([^()]*)\)\s*$")
_CREDITS = re.compile(r"^(\d+(?:\.\d)?)(?:-(\d+(?:\.\d)?))? credits?\.$")
_TAUGHT = re.compile(r"^(Fall|Spring|Summer) (\d{4})$")
_SPACES = {" ": " ", "​": "", "–": "-"}


def default_budget(n_pages: int) -> int:
    """Pages = 1 (index) + subjects + distinct extra subjects; 3 attempts each."""
    return 3 * n_pages


def _plain(text: str) -> str:
    for a, b in _SPACES.items():
        text = text.replace(a, b)
    return " ".join(text.split())


# --- step 1: the index ----------------------------------------------------------------------


def parse_index(page: str) -> dict[str, tuple[str, str]]:
    """`SHORT → (Name, slug)` from `<a href="/courses/<slug>/">Name (SHORT)</a>`. The short name
    is the last parenthesized group; other links are ignored."""
    out: dict[str, tuple[str, str]] = {}
    for a in BeautifulSoup(page, "html.parser").find_all("a", href=True):
        m = _LINK.match(str(a["href"]))
        text = _plain(a.get_text())
        s = _SHORT.search(text)
        if m and s:
            out.setdefault(_plain(s.group(1)), (text[: s.start()].strip(), m.group(1)))
    return out


# --- step 3: entries ------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    course: Course | None  # None: skipped
    reason: str | None


def _codes(text: str) -> list[str] | None:
    """`COMP SCI/MATH 240` → `["COMP SCI 240", "MATH 240"]` (normalized), or None."""
    subjects, _, number = _plain(text).rpartition(" ")
    if not subjects or not number.isdigit():
        return None
    return [normalize_code(f"{s.strip()} {number}") or f"{s.strip()} {number}"
            for s in subjects.split("/") if s.strip()]


def _extras(block: Tag) -> dict[str, Tag]:
    out: dict[str, Tag] = {}
    for p in block.select("p.courseblockextra"):
        label, data = p.select_one(".cbextra-label"), p.select_one(".cbextra-data")
        if label is not None and data is not None:
            out.setdefault(_plain(label.get_text()).rstrip(":").strip(), data)
    return out


def _designations(data: Tag | None) -> dict:
    out: dict = {"breadths": [], "level": None, "gen_ed": None, "ls_credit": None}
    if data is None:
        return out
    for line in (_plain(x) for x in data.get_text("\n").split("\n")):
        prefix, sep, label = line.partition(" - ")
        if not sep or not label:
            continue
        value = {"code": label, "label": label}
        if prefix == "Breadth":
            out["breadths"].append(value)
        elif prefix == "Level" and out["level"] is None:
            out["level"] = value
        elif prefix == "Core GenEd" and out["gen_ed"] is None:
            out["gen_ed"] = value
        elif prefix == "L&S Credit" and out["ls_credit"] is None:
            out["ls_credit"] = value
    return out


def _last_taught(data: Tag | None) -> str | None:
    m = _TAUGHT.match(_plain(data.get_text())) if data is not None else None
    if m is None:
        return None
    try:
        return make_term(m.group(1), int(m.group(2)))
    except ValueError:
        return None


def parse_entry(block: Tag, stamp: str, summary: Summary) -> Entry:
    code_el = block.select_one(".courseblockcode")
    codes = _codes(code_el.get_text()) if code_el else None
    if not codes:
        return Entry(None, "no course code")
    valid = sorted({c for c in codes if CODE_PATTERN.match(c)})
    summary.dropped_codes += len(set(codes)) - len(valid)
    if not valid or not CODE_PATTERN.match(min(codes)):
        return Entry(None, "invalid primary code")
    primary = valid[0]

    title_el = block.select_one(".courseblocktitle")
    title_text = _plain(title_el.get_text()) if title_el else ""
    _, dash, title = title_text.partition(" — ")
    title = capped(title, "title", summary) if dash else None
    if not title:
        return Entry(None, "no title")

    credits_el = block.select_one(".courseblockcredits")
    m = _CREDITS.match(_plain(credits_el.get_text())) if credits_el else None
    if m is None:
        return Entry(None, "credits not parsable")
    lo = float(m.group(1))
    hi = float(m.group(2)) if m.group(2) else lo
    if not (0 <= lo <= hi <= 99.9 and hi > 0):
        return Entry(None, "credits out of range")

    extras = _extras(block)
    desc_el = block.select_one(".courseblockdesc")
    requisites = capped(_plain(extras["Requisites"].get_text()), "requisites_text", summary) \
        if "Requisites" in extras else None
    if requisites is not None and requisites.lower() == "none":
        requisites = None
    repeat = extras.get("Repeatable for Credit")
    course = Course(
        course_id=f"guide:{primary}",
        codes=[{"code": c, "subject_short": c.rpartition(" ")[0],
                "catalog_number": c.rpartition(" ")[2], "is_primary": c == primary}
               for c in valid],
        title=title,
        credits_min=int(lo) if lo.is_integer() else lo,
        credits_max=int(hi) if hi.is_integer() else hi,
        description=capped(_plain(desc_el.get_text(" ")), "description", summary)
        if desc_el else None,
        requisites_text=requisites,
        typically_offered=None,
        **_designations(extras.get("Course Designation")),
        repeatable=repeat is not None and _plain(repeat.get_text()).startswith("Yes"),
        last_taught_term=_last_taught(extras.get("Last Taught")),
        source_term=None,
        active=True,
        fetched_at=stamp,
    )
    return Entry(course, None)


def parse_page(page: str, slug: str, stamp: str, summary: Summary) -> list[Course]:
    """Every entry on one subject page, in page order. Zero entries, or more than 5% skipped,
    stops the run (the page format has probably changed)."""
    blocks = BeautifulSoup(page, "html.parser").select("div.courseblock")
    if not blocks:
        raise FetchError(f"{slug}: the page has no course entries")
    entries = [parse_entry(b, stamp, summary) for b in blocks]
    bad = [e.reason for e in entries if e.course is None]
    summary.skipped.update(r for r in bad if r)
    if len(bad) / len(blocks) > SKIP_LIMIT:
        raise FetchError(f"{slug}: {len(bad)} of {len(blocks)} entries failed the checks; "
                         "the Guide's format has probably changed")
    return [e.course for e in entries if e.course is not None]


# --- the run --------------------------------------------------------------------------------


def run_guide_fetch(
    client: UWClient,
    *,
    requested: list[str] | None = None,
    no_extras: bool = False,
    allow_shrink: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    data_dir: Path = DATA_DIR,
) -> Summary:
    chosen, extras = plan(requested, no_extras, data_dir)
    summary = Summary()
    stamp = iso(now())

    # Step 1: the index, and each requested subject checked against it.
    index = parse_index(client.get_text(INDEX))
    for s in chosen:
        name_slug = index.get(s["short"])
        if name_slug is None or name_slug[0].upper() != s["formal"].upper():
            raise FetchError(f"Guide index: {s['short']} is not {s['formal']!r} "
                             f"(got {name_slug[0] if name_slug else None!r})")

    # Step 2: subject pages, then each distinct extra subject's page once.
    pages: dict[str, list[Course]] = {}  # slug → courses in page order
    for s in chosen:
        slug = index[s["short"]][1]
        pages[slug] = parse_page(client.get_text(f"{BASE}/courses/{slug}/"), slug, stamp,
                                 summary)
    wanted = set(extras)
    extra_subjects = sorted({c.rpartition(" ")[0] for c in extras})
    kept_extras: list[Course] = []
    for short in extra_subjects:
        if short not in index:
            summary.not_found += sorted(c for c in extras if c.rpartition(" ")[0] == short)
            continue
        slug = index[short][1]
        found = parse_page(client.get_text(f"{BASE}/courses/{slug}/"), slug, stamp, summary)
        kept_extras += [c for c in found if {x.code for x in c.codes} & wanted]
    seen = {x.code for c in kept_extras for x in c.codes}
    summary.not_found += [c for c in extras if c not in seen and c not in summary.not_found]

    # Step 4: group by course_id. The whole course comes from one entry: the one on the primary
    # code's subject page if fetched, else the alphabetically first fetched slug; within a page,
    # the first in page order.
    slug_of = {short: slug for short, (_, slug) in index.items()}
    by_id: dict[str, list[tuple[str, Course]]] = defaultdict(list)
    for slug in sorted(pages):
        for c in pages[slug]:
            by_id[c.course_id].append((slug, c))
    for c in kept_extras:
        by_id[c.course_id].append((slug_of.get(c.primary.rpartition(" ")[0], "~"), c))
    fetched: dict[str, Course] = {}
    for cid, options in by_id.items():
        primary_slug = slug_of.get(options[0][1].primary.rpartition(" ")[0])
        best = next((c for s, c in options if s == primary_slug), options[0][1])
        fetched[cid] = best

    return merge_and_write(client, fetched, summary, source="guide", stamp=stamp,
                           fetched_subjects={s["short"] for s in chosen},
                           extras_fetched=bool(extras), allow_shrink=allow_shrink,
                           data_dir=data_dir)


def planned_pages(requested: list[str] | None, no_extras: bool, data_dir: Path
                  ) -> tuple[list[str], list[str]]:
    """For `--dry-run` and the budget: the subject shorts and the distinct extra subjects."""
    chosen, extras = plan(requested, no_extras, data_dir)
    return [s["short"] for s in chosen], sorted({c.rpartition(" ")[0] for c in extras})
