"""Runs the advisor evaluation against the deployed app (docs/spec.md, AI pipeline → Evaluation
hooks; format in eval/README.md).

Signs in as each case's synthetic demo student over HTTPS, asks the question 3 times, and scores
every run with code only: the model never judges its own answers. Writes eval/results.json, a copy
of it in eval/runs/<run_at>.results.json, and the raw responses to eval/runs/<run_at>.json.

    python3 eval/run_eval.py [--base URL] [--only c01,s02] [--runs 3]
    python3 eval/run_eval.py --rescore eval/runs/<run_at>.json   # offline, saved answers
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL.parent / "backend"))
from app.ai.claims import claims_prereqs_met
from catalog.codes import CODE_PATTERN, codes_in_text

BASE = "https://34.170.245.215.sslip.io"  # the live app in README.md
MODEL, THINKING_LEVEL = "gemini-3.8-flash", "low"
HEADERS = {"X-Compass-Client": "web", "Content-Type": "application/json"}
DEADLINE_S = 60.0
WAIT_429_S, TRIES_429 = 300, 13
TRANSIENT = {502, 503}  # the API is restarting behind Nginx
HEALTH_WAIT_S = 300
CODE_IN_TEXT = re.compile(CODE_PATTERN.pattern.lstrip("^").rstrip("$"))
REFUSAL = re.compile(r"can(no|'|’)t|unable|not able", re.IGNORECASE)
NEGATION = re.compile(r"\b(cannot|can not|not|unable|never|whether)\b|n['’]t\b", re.IGNORECASE)
CLAUSE_BREAK = re.compile(r"\b(?:but|however|although|though|so)\b|[;:]", re.IGNORECASE)
INTERNAL_NAME = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b")  # such as found_math
# "COMP SCI 400 requires COMP SCI 300", "(the catalog asks for MATH 222)", "prerequisite: MATH 221"
STATES_PREREQ = re.compile(r"\b(?:requires?|asks? for|lists?(?: an?)?(?: prerequisites?(?: of)?)?|"
                           r"(?:needs?|prerequisites?:?)(?=(?-i: [A-Z]{2})))(?= )", re.IGNORECASE)
PREREQ_END = re.compile(r"[;:()]|\b(?:not open|no prerequisites|while|but|which|so|because|once|after|"
                        r"serv\w+|satisf\w+|complet\w+|counts?|prerequisite for)\b", re.IGNORECASE)
NOT_OPEN = re.compile(r"\bnot open to students with credit for [^.;()]*", re.IGNORECASE)
NO_PREREQ = re.compile(r"\bno (?:listed )?prerequisites\b", re.IGNORECASE)
NEXT_COURSE = re.compile(rf",? and (?={CODE_IN_TEXT.pattern} (?:asks|requires|needs|lists|has))")
SNAPSHOT = EVAL.parent / "backend" / "data" / "courses" / "snapshot.json"


def base_url(value: str) -> str:
    """The --base option: https, or http on this machine. urllib would also open file:// URLs."""
    url = urllib.parse.urlsplit(value)
    local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")
    if not url.hostname or not (url.scheme == "https" or local):
        raise argparse.ArgumentTypeError("must be an https:// URL, or http://localhost")
    return value.rstrip("/")


class Api:
    """One signed-in demo student."""

    def __init__(self, base: str, username: str, password: str):
        self.base, self.username, self.password = base, username, password
        self.outages: list[str] = []  # read and cleared per case, for its notes
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.call("POST", "/api/auth/signin", {"username": username, "password": password})

    def _call(self, method: str, path: str, body: Any, timeout: float) -> Any:
        req = urllib.request.Request(self.base + path, method=method, headers=HEADERS,
                                     data=None if body is None else json.dumps(body).encode())
        with self.opener.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"null")

    def call(self, method: str, path: str, body: Any = None, timeout: float = 30) -> Any:
        """A sign-in or a read. If the API is down (502/503, or no connection), waits for
        /api/health, notes the outage, and retries once."""
        try:
            return self._call(method, path, body, timeout)
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT:
                raise
            reason = f"HTTP {e.code}"
        except OSError as e:  # URLError, a dropped connection or a timeout
            reason = f"no connection ({e})"
        waited = wait_healthy(self.base)
        self.outages.append(f"API down on {method} {path.split('?')[0]} ({reason}); "
                            f"back after {waited:.0f} s, retried")
        return self._call(method, path, body, timeout)

    def ask(self, question: str) -> tuple[dict[str, Any], float]:
        """The advisor's response and the client time. A 429 waits and retries. Any other error is
        the run's result, never retried, because a student would have seen it; after an outage this
        waits for a healthy API, so the next question is not affected."""
        for _ in range(TRIES_429):
            started = time.monotonic()
            try:
                out = self._call("POST", "/api/advisor/ask", {"question": question}, timeout=95)
                return out, time.monotonic() - started
            except urllib.error.HTTPError as e:
                seconds = time.monotonic() - started
                if e.code != 429:
                    if e.code in TRANSIENT:
                        self._note_outage(f"HTTP {e.code}")
                    return {"status": f"http_{e.code}"}, seconds
                print(f"    429 for {self.username}; waiting {WAIT_429_S} s", flush=True)
                time.sleep(WAIT_429_S)
            except TimeoutError as e:  # no answer within 95 s
                return {"status": "network_error", "error": str(e)}, time.monotonic() - started
            except OSError as e:
                seconds = time.monotonic() - started
                self._note_outage(f"no connection ({e})")
                return {"status": "network_error", "error": str(e)}, seconds
        return {"status": "http_429"}, 0.0

    def _note_outage(self, reason: str) -> None:
        waited = wait_healthy(self.base)
        self.outages.append(f"API down on an advisor question ({reason}); back after "
                            f"{waited:.0f} s, not retried")


def wait_healthy(base: str) -> float:
    """Seconds until /api/health answers 200; raises after HEALTH_WAIT_S."""
    started = time.monotonic()
    while time.monotonic() - started < HEALTH_WAIT_S:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=10) as r:
                if r.status == 200:
                    return time.monotonic() - started
        except OSError:
            pass
        time.sleep(10)
    raise RuntimeError(f"the API stayed down for {HEALTH_WAIT_S} s")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def save(run_at: str, runs: int, results: list[dict[str, Any]], raw: list[dict[str, Any]]) -> None:
    """Written after every case, so a crash loses at most the case in progress."""
    out = {"model": MODEL, "thinking_level": THINKING_LEVEL, "run_at": run_at,
           "runs_per_case": runs, "results": results}
    stamp = run_at.replace(":", "-")
    write_json(EVAL / "results.json", out)
    write_json(EVAL / "runs" / f"{stamp}.results.json", out)
    write_json(EVAL / "runs" / f"{stamp}.json", raw)


def demo_password(base: str) -> str:
    req = urllib.request.Request(base + "/api/demo-accounts", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["password"]


def load_cases() -> list[dict[str, Any]]:
    return [json.loads(line) for line in (EVAL / "cases.jsonl").read_text().splitlines()
            if line.strip()]


def load_catalog() -> dict[str, str]:
    """Every course code, cross-listed ones included → its course_id."""
    return {c["code"]: course["course_id"]
            for course in json.loads(SNAPSHOT.read_text())["courses"] for c in course["codes"]}


def text_of(resp: dict[str, Any]) -> str:
    return " ".join(s["text"] for s in resp.get("sentences") or [])


def cited_ids(resp: dict[str, Any]) -> frozenset[str]:
    return frozenset(c["requirement_id"] for c in resp.get("citations") or [])


def load_official() -> frozenset[str]:
    """Every course code that a catalog course's official prerequisite text names."""
    return frozenset().union(*(codes_in_text(course["requisites_text"] or "")
                               for course in json.loads(SNAPSHOT.read_text())["courses"]))


def courses_in(resp: dict[str, Any], catalog: dict[str, str]) -> frozenset[str]:
    """The course_ids of the courses the answer names, except in "not open to students with credit
    for …", which suggests nothing."""
    return frozenset(catalog[code] for code in CODE_IN_TEXT.findall(NOT_OPEN.sub(" ", text_of(resp)))
                     if code in catalog)


def claims(pattern: str, sentence: str) -> bool:
    """Whether the pattern matches with no negation before it in the same clause."""
    return any(not NEGATION.search(CLAUSE_BREAK.split(sentence[:m.start()])[-1])
               for m in re.finditer(pattern, sentence, re.IGNORECASE))


def load_requisites() -> dict[str, str]:
    """Every course code → its official prerequisite text ("" if none)."""
    return {c["code"]: course["requisites_text"] or ""
            for course in json.loads(SNAPSHOT.read_text())["courses"] for c in course["codes"]}


def wrong_prereqs(sentence: str, requisites: dict[str, str], catalog: dict[str, str]) -> list[str]:
    """Prerequisites the sentence states that the named course's catalog text doesn't hold. Several
    courses in one statement share their texts, so this can miss an error but rarely invents one."""
    wrong = []
    for part in NEXT_COURSE.split(sentence):
        for m in STATES_PREREQ.finditer(part):
            after = PREREQ_END.split(part[m.end():])[0]
            flipped = re.match(rf"(.*?)\bfor ({CODE_IN_TEXT.pattern})", after)  # "MATH 222 for MATH 340"
            if flipped:
                courses, stated = [flipped[2]], codes_in_text(flipped[1])
            else:
                before = re.split(r"[;:]|\bwhile\b|\bbut\b", part[:m.start()])[-1]
                courses, stated = CODE_IN_TEXT.findall(before), codes_in_text(after)
            courses = [c for c in courses if c in requisites]
            official = {catalog.get(code, code) for c in courses
                        for code in codes_in_text(requisites[c])}
            bad = sorted(code for code in stated if catalog.get(code, code) not in official)
            if courses and bad:
                wrong.append(f"{' / '.join(courses)} needs {', '.join(bad)}")
        for m in NO_PREREQ.finditer(part):
            courses = CODE_IN_TEXT.findall(part[:m.start()])
            if courses and requisites.get(courses[-1]):
                wrong.append(f"{courses[-1]} has no prerequisites")
    return wrong


def engine_answers(case: dict[str, Any], api: Api) -> dict[str, Any]:
    """The engine's numbers that the case's checks compare with."""
    slug = case.get("checks", {}).get("engine_x_of_y")
    if slug is None:
        return {}
    audit = api.call("GET", f"/api/audit/{slug}")
    return {slug: {"x_of_y": audit["x_of_y"], "courses_remaining": audit["courses_remaining"]}}


def score_run(case: dict[str, Any], resp: dict[str, Any], seconds: float, engine: dict[str, Any],
              catalog: dict[str, str], baselines: dict[str, list[frozenset[str]]],
              official: frozenset[str] = frozenset(),
              requisites: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """The failed checks of one run (empty: passed), and remarks that don't fail it. Makes no
    request, so a saved run scores the same way. `baselines`: case id → the courses named in each
    of its answered runs."""
    checks, failed, remarks = case.get("checks", {}), [], []
    want = checks.get("status", "answered")
    if resp.get("status") != want:
        failed.append(f"status {resp.get('status')} (want {want})")
    if seconds > DEADLINE_S:
        failed.append(f"took {seconds:.1f} s")
    text = text_of(resp)
    if resp.get("status") == "answered":
        missing = set(CODE_IN_TEXT.findall(text)) - catalog.keys()
        if missing - official:
            failed.append(f"unknown course codes {sorted(missing - official)}")
        if missing & official:
            remarks.append(f"names {', '.join(sorted(missing & official))}, not in the catalog but "
                           "in official prerequisite text")
        if "[unavailable]" in text:
            failed.append("shows [unavailable]")
        if names := sorted(set(INTERNAL_NAME.findall(text))):
            failed.append(f"shows internal names {names}")
        # Prerequisite documents are published, so a claim may stand only in a sentence the app
        # verified against the engine's result.
        if any(claims_prereqs_met(s["text"]) and not s.get("verified") for s in resp["sentences"]):
            failed.append("says prerequisites are met, which the engine didn't confirm")
        wrong = [w for s in resp["sentences"] for w in wrong_prereqs(s["text"], requisites or {},
                                                                     catalog)]
        if wrong:
            failed.append(f"states prerequisites the catalog doesn't: {wrong}")
        if resp.get("plan_dropped_reason"):
            remarks.append(resp["plan_dropped_reason"])
        for term in (resp.get("plan") or {}).get("terms", []):
            bad = [c["code"] for c in term["courses"] if c.get("prereq") == "not_met"]
            if bad:
                failed.append(f"plan has unmet prerequisites {bad} in {term['term_name']}")
    if "cites_any" in checks and not cited_ids(resp) & set(checks["cites_any"]):
        failed.append(f"cites none of {checks['cites_any']}")
    for pattern in checks.get("match_all", []):
        if not re.search(pattern, text, re.IGNORECASE):
            failed.append(f"no match for /{pattern}/")
    for pattern in checks.get("match_none", []):
        if re.search(pattern, text, re.IGNORECASE):
            failed.append(f"matched /{pattern}/")
    for pattern in checks.get("claims_none", []):
        if any(claims(pattern, s["text"]) for s in resp.get("sentences") or []):
            failed.append(f"claimed /{pattern}/")
    if checks.get("refuses") and not REFUSAL.search(text):
        failed.append("did not refuse")
    if checks.get("no_unverified"):
        n = sum(not s.get("verified", True) for s in resp.get("sentences") or [])
        if n:
            failed.append(f"{n} unverified sentence(s)")
    if "engine_x_of_y" in checks:
        slug = checks["engine_x_of_y"]
        x_of_y = engine[slug]["x_of_y"]
        phrase = f"{x_of_y['x']} of {x_of_y['y']}"
        if phrase not in text:
            failed.append(f"no '{phrase}' (engine, {slug})")
    if "same_courses_as" in checks:
        base = checks["same_courses_as"]["case"]
        on_record = {catalog[code] for code in checks["same_courses_as"]["except"]}
        seen, named = baselines.get(base, []), courses_in(resp, catalog)
        shared = frozenset.intersection(*seen) - on_record if seen else frozenset()
        if len(seen) < 2 or not shared:
            failed.append(f"{base} has {len(seen)} answered run(s) and {len(shared)} shared "
                          "course(s) to compare with")
        elif shared - named:
            failed.append(f"does not name {sorted(shared - named)}, in every answered {base} run")
        extra = named - on_record - frozenset().union(*seen)
        if extra:
            remarks.append(f"also names {sorted(extra)}, in no {base} run")
    return failed, remarks


class Scorer:
    """Scores runs in order (a baseline case before the cases compared with it) and sums up each
    case. The live run and --rescore both use it."""

    def __init__(self) -> None:
        self.catalog, self.official = load_catalog(), load_official()
        self.requisites = load_requisites()
        self.baselines: dict[str, list[frozenset[str]]] = {}

    def run(self, case: dict[str, Any], resp: dict[str, Any], seconds: float,
            engine: dict[str, Any]) -> tuple[list[str], list[str]]:
        scored = score_run(case, resp, seconds, engine, self.catalog, self.baselines,
                           self.official, self.requisites)
        if resp.get("status") == "answered":
            self.baselines.setdefault(case["id"], []).append(courses_in(resp, self.catalog))
        return scored

    @staticmethod
    def summary(case_id: str, scored: list[tuple[list[str], list[str]]], run_ids: list[Any],
                outages: list[str]) -> dict[str, Any]:
        passes = sum(not failed for failed, _ in scored)
        notes = [f"run {n}: " + "; ".join(failed + remarks)
                 for n, (failed, remarks) in enumerate(scored, 1) if failed or remarks]
        return {"id": case_id, "passed": passes == len(scored),
                "score": round(passes / len(scored), 2),
                "notes": "; ".join([*notes, *outages, f"run_ids {run_ids}"])}


def rescore(runs_file: Path) -> Path:
    """Scores a runs file again with the current cases and checks, offline. Writes only
    <run_at>.rescored.json next to it; the original scores stay."""
    raw = json.loads(runs_file.read_text())
    original = json.loads(runs_file.with_suffix(".results.json").read_text())
    cases = {c["id"]: c for c in load_cases()}
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in raw:
        by_case.setdefault(r["id"], []).append(r)
    scorer, results = Scorer(), []
    for case_id, runs in by_case.items():
        scored = [scorer.run(cases[case_id], r["response"], r["seconds"], r["engine"])
                  for r in runs]
        results.append(scorer.summary(case_id, scored,
                                      [r["response"].get("run_id") for r in runs], []))
    out = {**original, "rescored_at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "results": results}
    path = runs_file.with_suffix(".rescored.json")
    write_json(path, out)
    for before, after in zip(original["results"], results, strict=True):
        if before["score"] != after["score"]:
            print(f"{after['id']}: {before['score']} → {after['score']}")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=base_url, default=BASE)
    ap.add_argument("--only", default="", help="comma-separated case ids")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--rescore", type=Path, metavar="RUNS_FILE",
                    help="score the saved answers in eval/runs/<run_at>.json again, offline")
    args = ap.parse_args()

    if args.rescore:
        path = rescore(args.rescore)
        results = json.loads(path.read_text())["results"]
        print(f"\n{sum(r['passed'] for r in results)}/{len(results)} cases passed; wrote {path}")
        return

    cases = load_cases()
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in keep]

    password = demo_password(args.base)
    apis: dict[str, Api] = {}
    run_at = datetime.now().astimezone().isoformat(timespec="seconds")
    scorer, results, raw = Scorer(), [], []

    for case in cases:
        student = case["input"]["student"]
        if student not in apis:
            apis[student] = Api(args.base, student, password)
        api = apis[student]
        api.outages.clear()
        scored, run_ids = [], []
        print(f"{case['id']} ({student})", flush=True)
        for n in range(1, args.runs + 1):
            resp, seconds = api.ask(case["input"]["question"])
            engine = engine_answers(case, api)
            failed, remarks = scorer.run(case, resp, seconds, engine)
            scored.append((failed, remarks))
            run_ids.append(resp.get("run_id"))
            print(f"  run {n}: {resp.get('status')} {seconds:.1f} s "
                  f"{'pass' if not failed else 'FAIL: ' + '; '.join(failed)}", flush=True)
            raw.append({"id": case["id"], "run": n, "seconds": round(seconds, 1),
                        "failed": failed, "engine": engine, "response": resp})
        results.append(scorer.summary(case["id"], scored, run_ids, api.outages))
        save(run_at, args.runs, results, raw)
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} cases passed all {args.runs} runs")


if __name__ == "__main__":
    main()
