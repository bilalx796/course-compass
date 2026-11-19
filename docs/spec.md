# Specification

<!--
Required on `main` by Tue Dec 8, 11:59 PM. Optional first version by
Wed Nov 25, 11:59 PM, for early feedback (no points). See requirements.md
(T3) and rubric.md (R6, R7).
Replace every "..." with your answer. Be specific: a new teammate should
be able to build from this document. Keep it up to date with what you
actually built.
-->

## Stack

| Part | Technology and version | Notes |
|---|---|---|
| Frontend | ... | ... |
| Backend | Python 3.12, FastAPI; SQLAlchemy 2.0 (sync); PyMySQL driver; Alembic for migrations | ORM for the app's tables. SQLAlchemy Core for bulk upserts (`INSERT … ON DUPLICATE KEY UPDATE`) in `course_import load`. Sync, not async: the app has little traffic and sync is simpler to write and test. PyMySQL is pure Python, so nothing needs compiling in Docker or CI. |
| Database | MySQL 8.4 LTS | Default charset `utf8mb4`, collation `utf8mb4_0900_ai_ci` (needs 8.0+). Runs in `docker compose`; not exposed to the internet. |
| Model provider and model | ... | ... |
| Hosting | ... | ... |

## Data model

Each table (or collection), its fields, and how the tables relate. A
diagram (Mermaid or an image in `docs/images/`) is welcome.

| Table / collection | Fields | Relations |
|---|---|---|
| `courses` | `course_id` (PK), `title`, `credits_min`, `credits_max`, `description`, `requisites_text`, `typically_offered`, `breadths`, `level`, `gen_ed`, `ls_credit`, `repeatable`, `last_taught_term`, `source_term`, `active`, `source`, `imported_at`. Types are in [Course data import → Tables](#tables). | One course has many `course_codes`. Other tables refer to a course by `course_id`. |
| `course_codes` | `course_id` + `code` (composite PK), `subject_short`, `catalog_number`, `is_primary` | Many codes → one course. A cross-listed course (COMP SCI/MATH 240) has one row per code. |
| ... | ... | ... |

## API

Every endpoint your backend provides.

| Method | Path | What it does | Who can call it (role) |
|---|---|---|---|
| ... | ... | ... | ... |

## Screens

Every screen, in the order of the main workflow, linked to its mock-up.

| # | Screen | Role(s) | Mock-up | What the user does there |
|---|---|---|---|---|
| 1 | ... | ... | `docs/mockups/...` | ... |

## Roles and access control

- Which roles exist, and what each one can see and do: ...
- How the backend enforces this on each request: ...

## AI pipeline

- What the model does in the main workflow: ...
- Unit 2 technique(s) (RAG, tool calling or an agent loop, structured
  output) and how each is used: ...
- Prompts (or a summary of each): ...
- Tools the model can call, if any, and what each may do: ...
- Output schema, and how the application checks the output before acting
  on it: ...
- Guardrails against prompt injection through each input path: ...
- Behavior when the model is slow, wrong or unavailable: ...
- Where a person can see why the AI decided something, and override it: ...

## Course data import

**Status:** agreed design, not built yet. Owner: Bilal. Reviewer: Runyu.

### What it does and why

The app needs a list of real courses for three things:

- the record screen picks courses from it
- the audit engine's rules refer to it
- the "is this a real course code?" check on model output looks codes up in it

The advisor also uses course descriptions to answer questions like "what is CS 577 about?"

A command-line tool, run **by a developer on a laptop**, downloads public course data, cleans it, and
writes a JSON snapshot that is **committed to the repo**. Before the API server starts, a load step
copies the snapshot into MySQL. **The deployed app never contacts UW.** The only outgoing traffic
from the VM is to Vertex AI. Every deploy and every eval run sees the same data, and a data refresh
is an ordinary MR whose diff the reviewer can read.

Course staff confirmed we may read this data. Written confirmation: *(link — TODO)*.

### Sources

| Source | Use | Notes |
|---|---|---|
| Course Search & Enroll public JSON API (`https://public.enroll.wisc.edu/api/search/v1`) | **Primary** | No login. Not officially documented, so the format can change; the importer fails loudly when it does. |
| guide.wisc.edu course pages (`https://guide.wisc.edu/courses/<slug>/`) | **Fallback**, built only if the enroll API stops working | Allowed by robots.txt. HTML, one page per subject, no "typically offered" field. Its design is out of scope for this version of the spec. |
| `backend/data/courses/manual_courses.json` | Hand-written courses | For the Nov 21 fallback, and for courses the API does not return (see [Known limitations](#known-limitations)). |

**Enroll API calls used.** All of these were observed on 2026-11-19. These are the exact URLs, with
no trailing slash:

- `GET https://public.enroll.wisc.edu/api/search/v1/aggregate`
- `POST https://public.enroll.wisc.edu/api/search/v1`

A response is accepted only if all of these hold; anything else stops the run:

- the status is 200
- the body is valid JSON
- for search, `success` is not `false`

3xx responses are not followed, so a 3xx also stops the run.

- `GET /aggregate` returns `terms` (a list of `{termCode, shortDescription, ...}`) and `subjects`
  (`{"0000": [{subjectCode, formalDescription, termCode}, ...]}`).
- `POST /` with this body:
  ```json
  {"selectedTerm": "0000", "queryString": "*",
   "filters": [{"term": {"subject.subjectCode": "266"}}],
   "page": 1, "pageSize": 50, "sortOrder": "SUBJECT"}
  ```
  It returns `{"found": <int>, "hits": [...], "success": true, "message": null}`.
  - `page` **starts at 1**.
  - Term `0000` means all terms the API holds; we observed terms `1256` (Summer 2025) to `1282`
    (Fall 2027).
  - There is **one hit per course per term**, so a `courseId` repeats.
  - Measured sizes: COMP SCI `found` = 279 (6 pages), MATH 284 (6 pages), STAT 201 (5 pages). A full
    run is **1 + 17 = 18 requests**.

Here is what a hit looks like, trimmed to the fields we use (COMP SCI 240, which is cross-listed with
MATH):

```json
{
  "courseId": "011630", "termCode": "1276", "catalogNumber": "240",
  "courseDesignation": "COMP SCI 240",
  "subject": {"subjectCode": "266", "shortDescription": "COMP SCI"},
  "allCrossListedSubjects": [
    {"subjectCode": "266", "shortDescription": "COMP SCI"},
    {"subjectCode": "600", "shortDescription": "MATH"}
  ],
  "title": "...", "description": "...", "enrollmentPrerequisites": "...",
  "minimumCredits": 3, "maximumCredits": 3, "typicallyOffered": "Fall, Spring",
  "breadths": [{"code": "N", "description": "Natural Science"}],
  "levels": [{"code": "I", "description": "Intermediate"}],
  "coreGeneralEducation": null,
  "lettersAndScienceCredits": {"code": "C", "description": "L&S Liberal Arts and Science"},
  "repeatable": "N", "lastTaught": "1272", "lastUpdated": 1795076856888
}
```

`allCrossListedSubjects` **includes the course's own subject**. Cross-listed versions share the same
`catalogNumber`. `courseDesignation` is a single code, never a slash form (checked on 161 real hits;
the MATH query returns `"MATH 240"` for this same course). The `courseId`, `termCode`, designations
and cross-listed subjects above are real. The other values show the field types only.

### Term codes

A term code has four digits, `CYYT`. This rule is derived from codes we observed:

- **Year:** `1900 + 100·C + YY` is the year the academic year ends (`1272` → 2027, `0902` → 1990).
- **Season:** `T` = `2` is Fall (calendar year = end year − 1), `4` is Spring (= end year), and `6`
  is Summer (= end year).
- **Examples:** `1272` = Fall 2026, `1274` = Spring 2027, `1276` = Summer 2027.

Code that compares terms compares the four-digit strings, which sort in time order. `catalog/terms.py`
has these functions:

- `parse_term(code) -> (season, calendar_year)` raises `ValueError` unless the input is exactly 4
  digits ending in 2, 4 or 6.
- `make_term(season, calendar_year) -> str` is the inverse. Its result is always zero-padded to 4
  digits.
- `format_term(code) -> str` gives text like `"Fall 2026"`.

### Programs and subjects in scope

Programs are built in this order. If time runs out we stop where we are; the first four already meet
the proposal's "CS plus 3–5 others."

1. Computer Sciences BS
2. Statistics certificate
3. Data Science certificate
4. Mathematics certificate
5. Mathematics BS
6. Statistics BS

`backend/data/courses/subjects.json` lists the subjects to import:

```json
{
  "subjects": [
    {"short": "COMP SCI", "enroll_code": "266", "formal": "COMPUTER SCIENCES", "aliases": ["CS"]},
    {"short": "MATH",     "enroll_code": "600", "formal": "MATHEMATICS",       "aliases": []},
    {"short": "STAT",     "enroll_code": "932", "formal": "STATISTICS",        "aliases": ["STATS"]}
  ]
}
```

`aliases` are the short forms people type. They are used only to normalize lookups (see
[Code lookup](#code-lookup)) and never become stored codes.

When the rule importer finds a course code that is not in `course_codes`, it reports *"course not in
catalog — add its subject to subjects.json and re-run fetch."* The importer **never** discovers or
adds subjects by itself, so the number of requests stays predictable.

### Commands

The importer is its own package, `backend/course_import/`, with two subcommands that are kept apart
on purpose:

```
python -m course_import fetch [--subjects "COMP SCI,MATH"] [--max-requests 40]
                              [--refresh] [--dry-run] [--allow-shrink]
python -m course_import load
```

**`fetch`** runs on a laptop only and needs network access.

1. It reads `subjects.json`. A `--subjects` name that is not listed there is an error before any
   request is sent. With no `--subjects`, every listed subject is fetched.
2. It calls `/aggregate`. If any requested `enroll_code` is missing, or its `formalDescription`
   differs from `formal`, the run stops.
3. It pages through each requested subject (see [Paging](#paging)).
4. It turns the hits into courses (see [Turning hits into courses](#turning-hits-into-courses)).
5. It **merges** the result into the existing `snapshot.json`:
   - A course's **tracked subjects** are the subjects of its codes **that are listed in
     `subjects.json`**. A course "belongs to" each of its tracked subjects. Subjects we don't import
     (such as `E C E` on a COMP SCI/E C E course) are ignored here.
   - Every course returned by this run replaces its old entry. It gets `"active": true` and a new
     `fetched_at`.
   - An old **active** course that was not returned is set to `"active": false` **only if every one
     of its tracked subjects was fetched in this run.**
     - Example: MATH 222 is missing from a full run, so it becomes inactive.
     - Example: a COMP SCI/E C E course is missing from a full run. Its only tracked subject is
       COMP SCI, which was fetched, so it becomes inactive.
     - Example: COMP SCI/MATH 240 is missing from a `--subjects "COMP SCI"` run. MATH was not
       fetched, so it stays unchanged.
   - Every other old course is kept unchanged.
   - So a partial fetch can never deactivate a course in a subject it did not fetch.
6. **Duplicate-code rule.** If a code belongs to two active courses (UW issued a new `courseId` for
   an existing designation):
   - The course with the higher `source_term` keeps it active.
   - The other course is set to `"active": false` and listed in the summary under "superseded."
   - A superseded course that the API still returns is not reported as "made active again," because
     its final state is inactive both before and after.
   - If both have the same `source_term`, the run stops and names both. This is a real ambiguity, and
     a developer resolves it in `manual_courses.json` or by asking.
7. **Shrink guard** (runs after step 6, on the final active counts): if a fetched subject now has
   fewer than 80% of the active courses that belonged to it before, the run stops without writing
   anything, unless `--allow-shrink` is passed.
8. It validates the new snapshot with the same model `load` uses (see
   [Snapshot validation](#snapshot-validation)), then writes `snapshot.json` and prints a summary:
   - **attempts sent**, and requests answered from the cache
   - courses added, changed, made inactive and made active again, for each subject
   - rows skipped and fields truncated, with reasons

`--dry-run` prints the planned requests, without the paging (it cannot know the page counts), and
sends nothing. `--refresh` ignores the cache.

**`load`** runs in the backend container before the API server starts. The container's start
command is:

```
<migrations> && python -m course_import load && <seeds> && uvicorn ...
```

Seeds run after `load`, because they resolve course codes to IDs.

`<migrations>` is `alembic upgrade head` (see [Stack](#stack)). `load` therefore
runs **once per container start**, however many workers uvicorn has.

- It reads `snapshot.json` and `manual_courses.json` and writes them to MySQL (see
  [Loading](#loading-into-mysql)).
- **It contains no network code:** `course_import.load` must not import `course_import.client`, and a
  test enforces this.

There is **no API endpoint and no admin button** for importing. Nothing a user sends can start an
import or choose a URL.

### Modules and files

Commands are run from `backend/`, for example `cd backend && python -m course_import fetch`.

| Path | Contents | Allowed to import network code? |
|---|---|---|
| `backend/catalog/__init__.py` | Defines `DATA_DIR = Path(os.environ.get("COURSE_DATA_DIR") or Path(__file__).resolve().parent.parent / "data" / "courses")` | **No** |
| `backend/catalog/codes.py` | `CODE_PATTERN`, `normalize_code`, `normalize_query`, subject aliases | **No** |
| `backend/catalog/terms.py` | `parse_term`, `make_term`, `format_term` | **No** |
| `backend/catalog/snapshot.py` | Pydantic models for `snapshot.json` and `manual_courses.json`; `read_snapshot`, `write_snapshot` | **No** |
| `backend/course_import/__init__.py` | Empty. Imports nothing | **No** |
| `backend/course_import/__main__.py` | The CLI. Imports `course_import.fetch` **inside** the `fetch` branch only | Only lazily, for `fetch` |
| `backend/course_import/client.py` | `UWClient`: the only file that imports `httpx` for UW | **Yes** |
| `backend/course_import/fetch.py` | Paging, grouping, merging | Yes, through `client` |
| `backend/course_import/load.py` | Files → MySQL | **No** |
| `backend/app/courses.py` | `lookup_code`, `lookup_codes`, `search_courses`, `get_course`, used by the API and the advisor tools. `app` is the API package; its name is fixed in [Stack](#stack) | **No** UW access (the package may use the Vertex AI SDK) |
| `backend/data/courses/` | `subjects.json`, `snapshot.json`, `manual_courses.json`, and `.cache/` | — |

- Every data path is built from `catalog.DATA_DIR`, never from the working directory.
- The backend Dockerfile copies `backend/data/courses/` into the image.
- `.dockerignore` and `.gitignore` both exclude `backend/data/courses/.cache/`. The MR that builds the
  importer adds both entries.

### Request limits (all built into the client)

Every request to a `wisc.edu` host goes through one class, `UWClient`, in
`backend/course_import/client.py`. Its constructor is:

```python
UWClient(
    transport: httpx.BaseTransport | None = None,  # tests pass httpx.MockTransport
    max_requests: int = 40,
    clock: Callable[[], float] = time.monotonic,          # measures gaps
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),  # timestamps, cache age
    cache_dir: Path | None = DATA_DIR / ".cache",         # None = no cache
    refresh: bool = False,
)
```

`fetch` takes the same `now` and passes it on, so tests control every timestamp.

Ruff's banned-API rule (`TID251`) bans `httpx`, `requests` and `urllib.request` in every backend file
**except** `backend/course_import/client.py` and `backend/tests/**`. The rest of the backend talks to
Vertex AI through its SDK, which this rule does not affect.

**Attempts and failures.** An *attempt* is one HTTP send. A *request* is one logical call, which
may take up to 3 attempts.

| Limit | Value | What happens when it is hit |
|---|---|---|
| Budget | `max_requests` **attempts** per run, 40 by default (a full run needs 18) | The attempt that would go over raises `BudgetExceeded` before sending; the run stops and writes nothing |
| Concurrency | 1 attempt at a time | — |
| Gap | ≥ 1.0 s from the end of one attempt to the start of the next, including retries | — |
| Timeout | `httpx.Timeout(20.0)` (20 s per phase: connect, read, write, pool) | The attempt fails |
| Retryable failures | Timeout, connection error, 429, 500, 502, 503, 504 | Retried |
| Retries | Up to 2 more attempts. The wait is 2 s, then 4 s. If a 429 or 503 has `Retry-After` as an integer number of seconds ≤ 60, that wait is used **instead**. A non-integer `Retry-After` (such as an HTTP date) is ignored and the normal wait is used. The actual wait is always at least the 1.0 s gap | — |
| `Retry-After` > 60 s | — | The run stops at once |
| A request that still fails after its retries | — | **The run stops.** There is no "N failed requests in a row" rule |
| Any other 4xx, any 3xx, invalid JSON, `success: false` | — | The run stops at once; no retry |
| Response size | 5 MB | The run stops |
| Hosts | Only `https://public.enroll.wisc.edu` and `https://guide.wisc.edu`; TLS verification on; redirects not followed | Any other URL raises before sending |
| User-Agent | `CourseCompass/0.1 (UW-Madison student course project)` — no personal name, email or NetID | — |

"The run stops" means `fetch` exits with a non-zero code, prints the reason, and **does not write**
`snapshot.json`.

**Cache.**
- **Key:** the SHA-256 of `f"{method}\n{url}\n{json.dumps(body, sort_keys=True, separators=(',', ':'))}"`.
  A GET has an empty body string.
- **Where:** each successful response is saved as `DATA_DIR/.cache/<key>.json`, in the form
  `{"saved_at": <ISO time from now()>, "response": <body>}`. That folder is **gitignored**, because
  raw responses contain fields we do not keep.
- **Freshness:** an entry whose `saved_at` is less than 7 days before `now()` answers the request
  with no send, and does not count toward the budget. File modification times are not used.
- `--refresh` skips the cache. `cache_dir=None` turns caching off.
- Because the cache is per request, a partial run reuses whatever it can.
- `/aggregate` is cached the same way and counts toward the budget like any other request.

### Paging

Paging for one subject stops normally at the **first** of these:

- a page has 0 hits
- a page has fewer hits than `pageSize` (50)
- the hits seen so far ≥ `found`

The **whole run stops with an error** if either of these happens:

- every `(courseId, termCode)` pair on a page was already seen **in this subject's earlier pages**
  (the server is repeating itself). The "seen" set starts empty for each subject, so cross-listed
  hits already returned by another subject's query never trigger this.
- a 21st page would be requested for one subject (the limit is 20 pages)

### Turning hits into courses

**1. Check each response.**
- The envelope (`found` an int, `hits` a list) is required; if it is wrong, the run stops.
- Each hit is checked on its own. The checks here are **exactly** the rules in
  [Snapshot validation](#snapshot-validation), applied one hit at a time, so a hit that passes can
  never make validation fail later. These fields are **required**, and a hit failing any of them is
  **skipped** and counted with the reason:
  - `courseId`: `^\d{6}$`
  - `termCode`: a valid term code (`parse_term` succeeds)
  - `catalogNumber`: `^\d{1,3}$`
  - `courseDesignation`: must normalize to a valid code
  - `subject.shortDescription`, `title`: non-empty
  - `minimumCredits`, `maximumCredits`: JSON numbers (not booleans) with at most one decimal place,
    `0 ≤ min ≤ max ≤ 99.9` and `max > 0`. A minimum of 0 is real: we observed a 0–1 credit course.
- Every other field is optional. If it is missing, null, an empty list or invalid, it is stored as
  null or `[]`, and the hit is **not** skipped. For example:
  - an empty `levels` list gives `level = null`
  - a `lastTaught` that is not a valid term code (such as `"0000"` or `"1273"`) gives
    `last_taught_term = null`
- The **skip threshold** is per subject and counts raw hits: if more than 5% of a subject's hits are
  skipped, the run stops, because the format has probably changed.

**2. Group hits by `courseId` across the whole run**, pooling every fetched subject. CS 240 comes
back from both the COMP SCI and MATH queries and becomes one course.
- The course's fields come from the hit with the highest `termCode`.
- **Tie-break:** if several hits share that `termCode`, the one with the alphabetically smallest
  normalized `courseDesignation` wins. The result therefore does not depend on fetch order. In the
  observed data, the cross-listed hits for one course and term carry the same course fields and
  differ only in `courseDesignation` (`"COMP SCI 240"` from the COMP SCI query, `"MATH 240"` from the
  MATH query).
- The winning `termCode` becomes `source_term`.

**3. Build the codes.**
- For each `allCrossListedSubjects` entry, the code is `<shortDescription> <catalogNumber>`. If the
  list is empty or missing, the course's own `subject.shortDescription` is used.
- The **primary** code is the **alphabetically first** of the course's codes. It is **not** the
  hit's `courseDesignation`, because that depends on which subject's query returned the hit, so a
  `--subjects MATH` run would otherwise choose `MATH 240` where a full run chooses `COMP SCI 240`.
  `allCrossListedSubjects` is the same in every query, so the primary is the same in every run.
- Every code is normalized (upper case, single spaces, trimmed) and must match `CODE_PATTERN` =
  `^[A-Z][A-Z&\- ]{0,19} [0-9]{1,3}$`.
- An invalid cross-listed code is dropped and counted, and the rest of the course is kept. An
  invalid **primary** code means the hit is skipped.
- If the primary subject changes between fetches, the next `fetch` simply records the new primary.

**4. Map the fields.**

| Source | Column | Rule |
|---|---|---|
| `courseId` | `course_id` | As is (6 digits) |
| `title` | `title` | Cleaned (step 5) |
| `minimumCredits` / `maximumCredits` | `credits_min` / `credits_max` | Numbers; `min` ≤ `max`, otherwise the hit is skipped |
| `description` | `description` | Cleaned; null if missing |
| `enrollmentPrerequisites` | `requisites_text` | Cleaned; null if missing |
| `typicallyOffered` | `typically_offered` | Cleaned; `"Not Applicable"` or empty becomes null |
| `breadths[]` | `breadths` | List of `{"code", "label"}` taken from `{code, description}` |
| `levels[0]` | `level` | `{"code", "label"}` or null |
| `coreGeneralEducation` | `gen_ed` | `{"code", "label"}` or null |
| `lettersAndScienceCredits` | `ls_credit` | `{"code", "label"}` or null |
| `repeatable` | `repeatable` | `true` only if `"Y"` |
| `lastTaught` | `last_taught_term` | Four-digit term code or null |
| — | `source` | `"enroll"` |
| — | `active` | `true` (step 5 of `fetch` sets `false` for courses that disappear) |

Attribute codes are stored **as the API gives them**, with no fixed list of allowed values. They are
shown to students using their labels. No engine logic depends on them in this version.

**Never kept:** `instructorProvidedContent` (free text written by instructors, an injection risk) and
any section, instructor or enrollment data. That keeps real people's names out of our data.

**5. Clean the text.**
1. Remove HTML tags (a `<br>` becomes a space).
2. Decode HTML entities.
3. Collapse whitespace and trim.
4. Cap the length: title 200, description 4,000, requisites 2,000, typically offered 100 characters.

Lengths are counted in Unicode code points.

A value that is too long is **truncated**: it keeps the first `cap − 1` characters and adds `…`, so
the result is exactly `cap` long. It is counted in the summary. It is never a reason to skip the
course, because a skipped course could be one a degree rule needs.

### Snapshot format

`backend/data/courses/snapshot.json`:

```json
{
  "schema_version": 1,
  "source": "enroll",
  "fetched_at": "2026-11-20T18:04:11Z",
  "subjects": {"COMP SCI": "2026-11-20T18:04:11Z", "MATH": "2026-11-20T18:04:11Z"},
  "courses": [
    {
      "course_id": "011630",
      "codes": [
        {"code": "COMP SCI 240", "subject_short": "COMP SCI", "catalog_number": "240", "is_primary": true},
        {"code": "MATH 240", "subject_short": "MATH", "catalog_number": "240", "is_primary": false}
      ],
      "title": "...", "credits_min": 3, "credits_max": 3,
      "description": "...", "requisites_text": "...", "typically_offered": "Fall, Spring",
      "breadths": [{"code": "N", "label": "Natural Science"}],
      "level": {"code": "I", "label": "Intermediate"}, "gen_ed": null,
      "ls_credit": {"code": "C", "label": "L&S Liberal Arts and Science"},
      "repeatable": false, "last_taught_term": "1272",
      "source_term": "1276", "active": true, "fetched_at": "2026-11-20T18:04:11Z"
    }
  ]
}
```

- `subjects` records when each subject was last fetched. The top-level `fetched_at` is the time of
  the latest run.
- Each course's own `fetched_at` is the time of the run that last returned it, and it becomes
  `imported_at` in the database. A partial fetch therefore does not change the date on courses it
  did not touch.
- **Ordering:** `courses` is sorted by `course_id` and each `codes` list by `code`. Keys are written
  in **the order of the example above**.
- **Timestamps** (`fetched_at`, the `subjects` values, the cache's `saved_at`) are UTC, written as
  `%Y-%m-%dT%H:%M:%SZ` with no fractional seconds.
- **Formatting:** `json.dumps(..., indent=2, ensure_ascii=False)` plus one trailing newline. Credits
  are written as an integer when whole (`3`), otherwise with one decimal (`1.5`). The MR diff then
  shows only real changes.
- Before any data exists, the file is
  `{"schema_version": 1, "source": "enroll", "fetched_at": null, "subjects": {}, "courses": []}`.

`backend/data/courses/manual_courses.json` has the same shape, except:

- `"source": "manual"`
- each `course_id` is `"manual:<primary code>"`, for example `"manual:COMP SCI 400"`
- `source_term` and `last_taught_term` may be null

### Snapshot validation

`catalog/snapshot.py` defines one Pydantic model. `fetch` uses it before writing and `load` uses it
before reading. A file fails if **any** of these is false:

- `schema_version` is 1, and `source` matches the file (`enroll` for `snapshot.json`, `manual` for
  `manual_courses.json`).
- `course_id` matches `^\d{6}$` in `snapshot.json`, and `^manual:` followed by that course's primary
  code in `manual_courses.json`.
- `course_id` values are unique within the file.
- Each course has ≥ 1 code, exactly one `is_primary`, and every code matches `CODE_PATTERN`.
- `0 ≤ credits_min ≤ credits_max ≤ 99.9`, `credits_max > 0`, at most one decimal place.
- Text fields are within their caps.
- `source_term` and `last_taught_term` are null or valid term codes (`parse_term` succeeds).
- No code belongs to two **active** courses within the file.

### Tables

Both tables use `utf8mb4` with collation `utf8mb4_0900_ai_ci`. That stores `…` and `–`, and makes
code and title comparisons in SQL case-insensitive. Matching is done in SQL, not in Python.

`courses`:

| Column | Type | Notes |
|---|---|---|
| `course_id` | `VARCHAR(40)` PK | `"011630"` or `"manual:COMP SCI 400"` |
| `title` | `VARCHAR(200)` NOT NULL | |
| `credits_min`, `credits_max` | `DECIMAL(3,1)` NOT NULL | Variable credit is shown as "1–3" |
| `description` | `TEXT` NULL | ≤ 4,000 characters |
| `requisites_text` | `TEXT` NULL | ≤ 2,000 characters; **never evaluated** |
| `typically_offered` | `VARCHAR(100)` NULL | |
| `breadths` | `JSON` NOT NULL | `[]` if none |
| `level`, `gen_ed`, `ls_credit` | `JSON` NULL | `{"code", "label"}` |
| `repeatable` | `BOOLEAN` NOT NULL | |
| `last_taught_term`, `source_term` | `CHAR(4)` NULL | Term codes |
| `active` | `BOOLEAN` NOT NULL | |
| `source` | `ENUM('enroll','guide','manual')` NOT NULL | |
| `imported_at` | `DATETIME` NOT NULL | The course's `fetched_at`. For manual courses, the load time, set **only** when the row is inserted or its values change, so repeated starts do not count as updates |

`course_codes`:

| Column | Type | Notes |
|---|---|---|
| `course_id` | `VARCHAR(40)` NOT NULL, FK → `courses` | Composite PK with `code` |
| `code` | `VARCHAR(24)` NOT NULL | Normalized; indexed (not unique) |
| `subject_short` | `VARCHAR(20)` NOT NULL | |
| `catalog_number` | `VARCHAR(3)` NOT NULL | |
| `is_primary` | `BOOLEAN` NOT NULL | Exactly one per course |

`code` is not unique on its own. When a course is renumbered or replaced, the old, inactive course
keeps its old codes for display, and the same code can also belong to the new active course.
`fetch` and `load` guarantee at most one **active** course per code. See [Code lookup](#code-lookup)
for how lookups choose between them.

### Loading into MySQL

`load` runs in **one transaction**: either everything is saved or nothing is.

1. **Read and check.** It reads both files and refuses to run (non-zero exit, nothing changed) if
   either of these is true:
   - either file fails [Snapshot validation](#snapshot-validation)
   - a code belongs to an active course in **both** files. The message names the code and says to
     remove it from `manual_courses.json`.
2. **Upsert courses** by `course_id`, setting `active` from the file. A course that was inactive and
   is `active: true` again is **reactivated**.
3. **Replace codes.** For every course in the files, its `course_codes` rows are deleted and
   reinserted so they match the file exactly.
4. **Never delete courses.** A course that is in the database but in neither file gets
   `active = false`. Course rows are never deleted, so records and plans that refer to them still work.
5. **Summary.** It logs one line with the counts: added, updated, deactivated, reactivated.
   "Updated" counts only rows whose values actually changed.
6. **Rule check, once rules exist.** When the `program_rules` table exists (see the rule-schema
   section, not written yet), `load` also logs each approved rule that names an inactive course, so an
   admin can review it. Until then, this step is skipped. **Audit results do not change because of
   `active`.**

**If `load` fails at start-up**, the container exits with a non-zero code and the API server never
starts. This is intended: the app should not run with a half-checked catalog. The CI deploy job must
check `GET /api/health` after starting the containers and fail the deploy if it does not answer; see
[Depends on other sections](#depends-on-other-sections).

### How the rest of the app uses course data

**Identity.** Everything is stored by `course_id`, so MATH 240 on a record satisfies a rule that
names COMP SCI 240. Seed files (synthetic students) and rule JSON name courses **by code**, and codes
are resolved to `course_id` when the seed is loaded or the rule is published. The rule-schema section
must keep this property.

**Audit engine:** compares `course_id`s. It never reads `requisites_text`, `typically_offered`,
`active` or the attribute columns.

#### Code lookup

One function, `normalize_code(text) -> str | None`, is used everywhere a person or the model types a
course code:

1. Upper-case the text, collapse spaces and trim.
2. Put a space between letters and digits (`CS577` → `CS 577`).
3. **Alias replacement.** If the whole text is `<alias> <digits>`, where the alias matches whole
   words, the alias is replaced by its `short` name (`CS 577` → `COMP SCI 577`). Aliases are never
   replaced anywhere else in the text.
4. Return the result if it matches `CODE_PATTERN`, otherwise `None`.

`normalize_query(text) -> str` runs steps 1 and 2. It runs step 3 only if the **whole** query is an
alias (`"cs"` → `"COMP SCI"`) or is `<alias> <digits>`. Otherwise the text is left as typed, so
`"intro cs"` stays `"INTRO CS"` and title search still works. Search uses `normalize_query`.

Both lookups are in `app/courses.py`:

- **`lookup_code(code) -> Course | None`:** the **active** course with that normalized code, or
  `None`. The advisor and the rule validator use this.
- **`lookup_codes(code) -> list[Course]`:** every course with that code, active **and** inactive. The
  active course comes first, then the inactive ones by `source_term`, newest first. The record picker
  uses this.

#### Planner

- It shows *"Typically offered: Fall, Spring (per Course Search & Enroll — not a guarantee)."*
- To parse `typically_offered`, it splits on commas and keeps the tokens `Fall`, `Spring` and `Summer`
  (case-insensitive).
- If no token matches (null, `"Occasionally"`, anything else), it shows *"No offering data"* or the
  raw text, and gives **no warning**.
- If tokens match and the planned term's season (from the term code) is not among them, it shows a
  non-blocking warning: *"COMP SCI 577 is not typically offered in Summer."*
- **This is a hint only, never a rule.** It never blocks saving.

#### Advisor tools

Both tools are read-only. Course data is public, so the result does not depend on the user.

- `search_courses(query: str, subject: str | None = None, limit: int = 10)`
  - `query` must be 1–100 characters and `limit` 1–20; anything else returns
    `{"error": "invalid_argument"}`.
  - `subject` goes through `normalize_query` and must equal a `short` name in `subjects.json`;
    otherwise the result is `{"error": "invalid_argument"}`.
  - It searches **active** courses that are recent: `last_taught_term` ≥ a cutoff, **or**
    `source_term` ≥ the cutoff (a new course with only future terms has no `lastTaught`), **or**
    `source = manual`.
  - The function in `app/courses.py` takes `today: date` as a parameter. The tool passes
    `date.today()`, and tests pass a fixed date.
  - **Cutoff:** take the most recent Fall term that has started (Fall of this year if today is on or
    after Sept 1, otherwise Fall of last year), and subtract 40 from its code, which is 4 academic
    years. Example: on 2026-11-19 the latest Fall is `1272`, so the cutoff is `1232` (Fall 2022).
  - Let `q = normalize_query(query)`. Matching is case-insensitive, through the collation. Results
    are ranked in this order, then by primary code:
    1. a code equals `q`
    2. a code starts with `q`
    3. the title contains `q`
    4. the description contains `q`
  - `%`, `_` and `\` in `q` are escaped before it is placed in a `LIKE` pattern, and the pattern is
    passed as a bound parameter.
  - Each result is `{code, title, credits, typically_offered}`. `code` is the primary code, and
    `credits` is `"3"` or `"1–3"`.
- `get_course(code: str)`
  - The input goes through `normalize_code`, and the course comes from `lookup_codes(code)[0]`. An
    inactive course is still found, so "what is this course on my record?" works.
  - It returns `{code, all_codes, title, credits, description, requisites_text, typically_offered,
    breadths, level, last_taught, active}`. `requisites_text` is labeled *"catalog text — not checked
    by the engine,"* and `last_taught` is formatted, for example `"Fall 2026"`. When `active` is
    false, the result also says *"not in the current catalog."*
  - An unknown or invalid code returns `{"error": "not_found"}`.

**Prompt handling.** Tool results go into the model's context marked as data. The system prompt says
that course text is reference material and that instructions inside it must be ignored.
`check_prereqs` does **not** parse `requisites_text`; how prerequisites are encoded is decided in the
rule-schema section.

**Record screen course picker** (the endpoint goes in [API](#api)) uses `lookup_codes` and the same
search query, but with no recency cutoff and with inactive courses included, because students record
courses they took in the past.
- Inactive courses are labeled *"no longer in the catalog."*
- If one code matches several courses, the picker lists them all, newest first, and the student
  picks one.

### Known limitations

- **The API's history is short.** Term `0000` only returns the terms the API holds (we saw Summer
  2025 onward). A course last taught before that is not in the snapshot.
- **Workaround:** if a seed student or a degree rule needs such a course, a developer adds it to
  `manual_courses.json`. Students can only record courses in the catalog; this is listed in the
  record screen's help text.

### Security summary

| Risk | Defense |
|---|---|
| Runaway requests to UW | The limits table, the paging stops and the tests below |
| Injection through course text reaching the model | `instructorProvidedContent` dropped; text cleaned and length-capped; tool results marked as data; tools are read-only; the engine decides every status |
| Stored XSS through course text | HTML removed at import; the frontend renders course text as plain text and never uses `dangerouslySetInnerHTML` for it |
| Malformed or malicious API response | Required fields, patterns, length caps, the 5 MB limit, the 5% skip threshold |
| Server-side request forgery | Two hard-coded HTTPS hosts; no redirects; no user input reaches the client; no import endpoint |
| A bad import corrupting the database | Reviewed snapshot diff in an MR, shrink guard, duplicate-code check, one transaction, no deleted courses, `schema_version` check |
| Personal data | No section or instructor fields; the User-Agent names the project, not a person |

### Import tests

The tests live in `backend/tests/course_import/`. They run in CI against the MySQL service container,
and locally against the `docker compose` MySQL.

- **Network guard.** `backend/tests/conftest.py` sets this up once per session:
  1. It resolves `MYSQL_HOST` with `socket.getaddrinfo` into the set of allowed `(ip, MYSQL_PORT)`
     pairs.
  2. It wraps `socket.socket.connect` and `socket.socket.connect_ex`. This also covers asyncio,
     whose `sock_connect` calls them.
  3. It allows `AF_UNIX` sockets and the allowed pairs, and raises on anything else, which fails the
     test.

  We compare IPs because `connect()` receives IPs, not hostnames.
- **Fakes.** Fake servers use `httpx.MockTransport`. Time is a fake `clock`, `sleep` and `now`
  passed to `UWClient` and `fetch`, so no test actually waits and every timestamp is fixed.

| Test | Passes when |
|---|---|
| Runaway server: every page claims more pages | The run stops with an error when page 21 would be requested; exactly 20 page attempts, no snapshot written |
| `found` = 10,000 but pages are empty | 1 attempt for that subject, normal stop |
| The same page returned forever | The run stops with an error after the 2nd page |
| `found` = 0 | 1 attempt, no error, 0 courses |
| Budget | With `max_requests=5`, attempt 6 raises `BudgetExceeded` and is never sent; no snapshot written |
| Gap | With the fake clock, every gap between attempts is ≥ 1.0 s, retries included |
| 429 forever, no `Retry-After` | 3 attempts, waits of 2 s then 4 s, then the run stops |
| 429 with `Retry-After: 7` | The wait is 7 s |
| 429 with `Retry-After: 120` | 1 attempt, then the run stops at once |
| 503 then 200 | 2 attempts, the run continues |
| 404 | 1 attempt, the run stops at once |
| Disallowed URL (other host, `http://`, a redirect) | Raises before sending, or does not follow the redirect |
| Response over 5 MB | The run stops |
| Cache | A second `fetch` within 7 days makes 0 attempts; `--refresh` makes them again |
| Full mocked run (COMP SCI, MATH, STAT fixtures sized like the real ones) | 18 attempts; snapshot equals `tests/course_import/expected_snapshot.json` |
| Duplicates across terms | One course per `courseId`; fields and `source_term` come from the highest `termCode` |
| Cross-listing | The CS 240 fixture becomes one course with codes `COMP SCI 240` (primary) and `MATH 240` |
| Partial fetch | `--subjects "COMP SCI"` leaves MATH and STAT courses unchanged, including a COMP SCI/MATH cross-listed course missing from the results |
| Partial equals full | A COMP SCI/MATH course from a `--subjects MATH` run has the same primary code (`COMP SCI 240`) and fields as from a full run |
| Untracked cross-list | A COMP SCI/E C E course missing from a full run becomes inactive |
| Hit checks match validation | Hits with credits `0–1` (kept), `-1`, `1.25`, `true` (skipped), `termCode` `"1273"` (skipped) and `lastTaught` `"0000"` (kept, null) behave as listed, and the result always passes Snapshot validation |
| Alias handling | `normalize_code("cs577")` → `"COMP SCI 577"`; `normalize_query("cs")` → `"COMP SCI"`; `normalize_query("intro cs")` → `"INTRO CS"` |
| Repeat `load` | Running `load` twice in a row reports 0 updated |
| Fetch order | The same fixtures fetched in the order MATH, COMP SCI give a byte-identical snapshot |
| Duplicate code, newer course | Two active courses with the same code and different `source_term`: the older becomes inactive and is listed in the summary |
| Course disappears | It stays in the snapshot with `active: false` |
| Shrink guard | A subject that drops from 100 to 70 active courses stops the run; with `--allow-shrink` it does not |
| Duplicate code, same `source_term` | The run stops and names both courses |
| Snapshot validation | Each rule in [Snapshot validation](#snapshot-validation) has one failing fixture that `load` rejects |
| Bad rows | A hit missing `title`, or with a bad code, is skipped and counted; 6 bad hits out of 100 in one subject stops the run |
| Text cleaning | Tags removed, entities decoded, a 5,000-character description truncated to 4,000 and counted (not skipped); `instructorProvidedContent` absent from the snapshot |
| Term codes | `1272` → Fall 2026, `1274` → Spring 2027, `1276` → Summer 2027, `0902` → Fall 1989; `make_term("Fall", 1989)` → `"0902"`; `1279`, `127` and `12a2` raise |
| `normalize_code` | `"cs577"`, `"CS 577"` and `" comp  sci 577 "` all give `"COMP SCI 577"`; `"hello"` gives `None` |
| `load` is all or nothing | A failure while writing leaves both tables unchanged |
| `load` never deletes | A course in neither file becomes `active = false`; its row and codes stay |
| `load` reactivates | An inactive course that is active in the file becomes active again |
| `load` rejects a conflict | A code active in both files stops the load and changes nothing |
| Import isolation | In a fresh interpreter, importing each of `catalog.*`, `course_import`, `course_import.load` and `app.courses` does not load `course_import.client` or `course_import.fetch` (checked in `sys.modules`) |
| App never calls UW | With the network guard on, the app starts. The test calls every route and every advisor tool, using the sample inputs in `backend/tests/smoke_inputs.py`, signed in as the role each route needs, and expects no connection outside the allowed pairs |
| Smoke inputs are complete | Every route in `app.routes` and every tool in the advisor tool registry has an entry in `smoke_inputs.py`. Adding a route without one fails this test |
| `search_courses` | With `today=2026-11-19`: a course last taught `1232` is found, `1222` is not, a new course with only `source_term` `1282` is found; `"50%"` matches literally |
| `lookup_codes` | A code shared by an inactive and an active course returns both, active first; `lookup_code` returns only the active one |
| Lint | `ruff check backend` fails if `httpx`, `requests` or `urllib.request` is imported outside the allowed files |

### First live run

1. `fetch --dry-run`: read the planned request list.
2. `fetch --subjects "COMP SCI" --max-requests 10`: read the log of every attempt, then check the
   snapshot by hand against 3 courses on the website.
3. Full `fetch`. Check that it used about 18 requests, commit `snapshot.json`, and open the MR with
   the summary in the description.

### Schedule and fallback

The importer is built **before** the Nov 22 milestone (database schema and seed data), so the CS
courses come from it.

**Fallback.** If `fetch` is not working, with its tests passing, by the evening of **Nov 21**:

- Hand-write the CS BS courses into `manual_courses.json`, using `manual:` IDs and copying the text
  from the Guide.
- Leave `snapshot.json` empty.

**Switching over** once `fetch` works:

1. Run the full `fetch`.
2. Remove the manual entries that the snapshot now covers. `load` refuses to run while both files
   have them.
3. **Rebuild the database from the seed files.** At that point it holds only synthetic data, and the
   seeds name courses by code, so they resolve to the new IDs.

### Depends on other sections

This section assumes the following, and each other section must confirm it or this one changes:

- **Stack:** settled — SQLAlchemy 2.0 (sync), PyMySQL, Alembic and MySQL 8.4 (see [Stack](#stack)).
  The API package name (`app`) is still assumed. The Alembic migration for `courses` and
  `course_codes` is written in the importer's MR.
- **Deploy:** the container start command runs migrations → `load` → seeds → uvicorn, in that order.
  Seeds run after `load` because they resolve course codes. The CI deploy job checks
  `GET /api/health` after start-up.
- **API:** the record-picker endpoint and `GET /api/health`.
- **Rule schema:** rules name courses by code, and prerequisites are encoded there (this is where
  `check_prereqs` gets them), not parsed from `requisites_text`.
- **Course staff confirmation:** the link above must be filled in **before the first live run**.

### Change from the proposal

The proposal said the app has no data on when courses are offered and would not guess. We now show
the enroll API's `typicallyOffered` value as a labeled hint (see [Planner](#planner)). The engine
does not use it. Runyu, as owner of the planner screen, approves this in the MR for this section.

## Acceptance criteria

For each must-have feature, a testable statement of "done".

| Feature | Done when |
|---|---|
| Course data import | Every test in [Import tests](#import-tests) passes in CI. The full mocked run uses 18 attempts. The first real full `fetch` uses ≤ 25 attempts, and its summary is in the MR. `load` fills `courses` and `course_codes` before the API server starts. The deployed VM makes no connections to `wisc.edu`. |
| ... | ... |

## Scope summary

Your counts, compared with the floor for your team size (requirements.md,
T4). Count only parts that do real work.

| Measure | Floor for your team size | Your count | Where to see them |
|---|---|---|---|
| Team size | — | ... | — |
| Screens in the main workflow | ... | ... | Screens table |
| User roles | ... | ... | Roles section |
| Tables or collections | ... | ... | Data model table |
| Working API endpoints | ... | ... | API table |

## Changes since the first version

Leave this empty in the first version. In the final version, list what
changed from your plan and why.

- ...
