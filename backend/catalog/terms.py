"""Term codes, `CYYT` (docs/spec.md, Course data import → Term codes).

`1900 + 100·C + YY` is the year the academic year ends; `T` is 2 (Fall, the calendar year before),
4 (Spring) or 6 (Summer). Four-digit codes sort in time order, so code compares the strings.
"""

from __future__ import annotations

import re
from typing import Literal

Season = Literal["Fall", "Spring", "Summer"]
_SEASON = {"2": "Fall", "4": "Spring", "6": "Summer"}
_DIGIT = {v: k for k, v in _SEASON.items()}
_TERM = re.compile(r"^\d{3}[246]$")


def is_term(code: object) -> bool:
    return isinstance(code, str) and bool(_TERM.match(code))


def parse_term(code: str) -> tuple[Season, int]:
    if not is_term(code):
        raise ValueError(f"not a term code: {code!r}")
    end_year = 1900 + 100 * int(code[0]) + int(code[1:3])
    season: Season = _SEASON[code[3]]  # type: ignore[assignment]
    return season, end_year - 1 if season == "Fall" else end_year


def make_term(season: Season, calendar_year: int) -> str:
    end_year = calendar_year + 1 if season == "Fall" else calendar_year
    n = end_year - 1900
    if season not in _DIGIT or not 0 <= n < 1000:
        raise ValueError(f"no term code for {season} {calendar_year}")
    return f"{n // 100}{n % 100:02d}{_DIGIT[season]}"


def format_term(code: str) -> str:
    season, year = parse_term(code)
    return f"{season} {year}"
