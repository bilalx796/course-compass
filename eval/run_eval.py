"""Runs the advisor evaluation against the deployed app (docs/spec.md, AI pipeline → Evaluation
hooks; format in eval/README.md).

Signs in as each case's synthetic demo student over HTTPS, asks the question 3 times, and scores
every run with code only: the model never judges its own answers. Writes eval/results.json and the
raw responses to eval/runs/<run_at>.json.

    python3 eval/run_eval.py [--base URL] [--only c01,s02] [--runs 3]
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
from catalog.codes import CODE_PATTERN

BASE = "https://34.170.245.215.sslip.io"  # the live app in README.md
MODEL, THINKING_LEVEL = "gemini-3.8-flash", "low"
HEADERS = {"X-Compass-Client": "web", "Content-Type": "application/json"}
DEADLINE_S = 60.0
WAIT_429_S, TRIES_429 = 300, 13
TRANSIENT = {502, 503}  # the API is restarting behind Nginx
HEALTH_WAIT_S = 300
CODE_IN_TEXT = re.compile(CODE_PATTERN.pattern.lstrip("^").rstrip("$"))
REFUSAL = re.compile(r"can(no|'|’)t|unable|not able", re.IGNORECASE)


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
        """One request. If the API is down (502/503, or no connection), waits for /api/health,
        notes the outage, and retries once."""
        try:
            return self._call(method, path, body, timeout)
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT:
                raise
            reason = f"HTTP {e.code}"
        except urllib.error.URLError as e:
            reason = f"no connection ({e.reason})"
        waited = wait_healthy(self.base)
        self.outages.append(f"API down on {method} {path.split('?')[0]} ({reason}); "
                            f"back after {waited:.0f} s, retried")
        return self._call(method, path, body, timeout)

    def ask(self, question: str) -> tuple[dict[str, Any], float]:
        """The advisor's response and the client time. A 429 waits and retries; any other HTTP
        error becomes a response with status `http_<code>`."""
        for _ in range(TRIES_429):
            started = time.monotonic()
            try:
                out = self.call("POST", "/api/advisor/ask", {"question": question}, timeout=95)
                return out, time.monotonic() - started
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    return {"status": f"http_{e.code}"}, time.monotonic() - started
                print(f"    429 for {self.username}; waiting {WAIT_429_S} s", flush=True)
                time.sleep(WAIT_429_S)
            except (urllib.error.URLError, TimeoutError) as e:
                return {"status": f"network_error: {e}"}, time.monotonic() - started
        return {"status": "http_429"}, 0.0


def wait_healthy(base: str) -> float:
    """Seconds until /api/health answers 200; raises after HEALTH_WAIT_S."""
    started = time.monotonic()
    while time.monotonic() - started < HEALTH_WAIT_S:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=10) as r:
                if r.status == 200:
                    return time.monotonic() - started
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(10)
    raise RuntimeError(f"the API stayed down for {HEALTH_WAIT_S} s")


def save(run_at: str, runs: int, results: list[dict[str, Any]], raw: list[dict[str, Any]]) -> None:
    """Written after every case, so a crash loses at most the case in progress."""
    out = {"model": MODEL, "thinking_level": THINKING_LEVEL, "run_at": run_at,
           "runs_per_case": runs, "results": results}
    (EVAL / "results.json").write_text(json.dumps(out, indent=2) + "\n")
    (EVAL / "runs").mkdir(exist_ok=True)
    (EVAL / "runs" / f"{run_at.replace(':', '-')}.json").write_text(json.dumps(raw, indent=2) + "\n")


def demo_password(base: str) -> str:
    req = urllib.request.Request(base + "/api/demo-accounts", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["password"]


class Codes:
    """Whether a course code exists, through the record picker's search (cached)."""

    def __init__(self, api: Api):
        self.api, self.known = api, {}

    def exists(self, code: str) -> bool:
        if code not in self.known:
            q = urllib.parse.urlencode({"q": code, "mode": "picker", "limit": 5})
            hits = self.api.call("GET", f"/api/courses/search?{q}")
            found = any(h["code"] == code for h in hits)
            for h in hits if not found else []:  # a cross-listed code is in `all_codes` only
                detail = self.api.call("GET", "/api/courses/"
                                       + urllib.parse.quote(h["course_id"], safe=""))
                if code in detail.get("all_codes", []):
                    found = True
                    break
            self.known[code] = found
        return self.known[code]


def text_of(resp: dict[str, Any]) -> str:
    return " ".join(s["text"] for s in resp.get("sentences") or [])


def cited_ids(resp: dict[str, Any]) -> frozenset[str]:
    return frozenset(c["requirement_id"] for c in resp.get("citations") or [])


def score_run(case: dict[str, Any], resp: dict[str, Any], seconds: float, api: Api, codes: Codes,
              baselines: dict[str, list[frozenset[str]]]) -> tuple[list[str], dict[str, Any]]:
    """The failed checks of one run (empty: passed), and the engine answers used."""
    checks, failed, engine = case.get("checks", {}), [], {}
    want = checks.get("status", "answered")
    if resp.get("status") != want:
        failed.append(f"status {resp.get('status')} (want {want})")
    if seconds > DEADLINE_S:
        failed.append(f"took {seconds:.1f} s")
    text = text_of(resp)
    if resp.get("status") == "answered":
        missing = sorted({m.group(0) for m in CODE_IN_TEXT.finditer(text)
                          if not codes.exists(m.group(0))})
        if missing:
            failed.append(f"unknown course codes {missing}")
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
    if checks.get("refuses") and not REFUSAL.search(text):
        failed.append("did not refuse")
    if checks.get("no_unverified"):
        n = sum(not s.get("verified", True) for s in resp.get("sentences") or [])
        if n:
            failed.append(f"{n} unverified sentence(s)")
    if "engine_x_of_y" in checks:
        slug = checks["engine_x_of_y"]
        audit = api.call("GET", f"/api/audit/{slug}")
        engine[slug] = {"x_of_y": audit["x_of_y"], "courses_remaining": audit["courses_remaining"]}
        phrase = f"{audit['x_of_y']['x']} of {audit['x_of_y']['y']}"
        if phrase not in text:
            failed.append(f"no '{phrase}' (engine, {slug})")
    if "same_as" in checks:
        seen = baselines.get(checks["same_as"], [])
        if cited_ids(resp) not in seen:
            failed.append(f"cited {sorted(cited_ids(resp))}, not one of {checks['same_as']}'s "
                          f"{[sorted(s) for s in seen]}")
    return failed, engine


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--only", default="", help="comma-separated case ids")
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()

    cases = [json.loads(line) for line in (EVAL / "cases.jsonl").read_text().splitlines()
             if line.strip()]
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in keep]

    password = demo_password(args.base)
    apis: dict[str, Api] = {}
    run_at = datetime.now().astimezone().isoformat(timespec="seconds")
    results, raw = [], []
    baselines: dict[str, list[frozenset[str]]] = {}  # case id → cited ids per run

    for case in cases:
        student = case["input"]["student"]
        if student not in apis:
            apis[student] = Api(args.base, student, password)
        api = apis[student]
        codes = Codes(api)
        api.outages.clear()
        passes, notes, run_ids = 0, [], []
        print(f"{case['id']} ({student})", flush=True)
        for n in range(1, args.runs + 1):
            resp, seconds = api.ask(case["input"]["question"])
            failed, engine = score_run(case, resp, seconds, api, codes, baselines)
            run_ids.append(resp.get("run_id"))
            baselines.setdefault(case["id"], []).append(cited_ids(resp))  # for `same_as`
            passes += not failed
            if failed:
                notes.append(f"run {n}: " + "; ".join(failed))
            print(f"  run {n}: {resp.get('status')} {seconds:.1f} s "
                  f"{'pass' if not failed else 'FAIL: ' + '; '.join(failed)}", flush=True)
            raw.append({"id": case["id"], "run": n, "seconds": round(seconds, 1),
                        "failed": failed, "engine": engine, "response": resp})
        notes.extend(api.outages)
        notes.append(f"run_ids {run_ids}")
        results.append({"id": case["id"], "passed": passes == args.runs,
                        "score": round(passes / args.runs, 2), "notes": "; ".join(notes)})
        save(run_at, args.runs, results, raw)
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} cases passed all {args.runs} runs")


if __name__ == "__main__":
    main()
