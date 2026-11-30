"""Untrusted-text guards used on every path to the model (docs/spec.md, AI pipeline → Untrusted
text). `find_instruction_lines` is a heuristic: it never deletes text and never blocks on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from audit_engine.validate import normalize_quote

_OPEN_OR_CLOSE = re.compile(r"<(/?untrusted)", re.IGNORECASE)
_KIND = re.compile(r"^[a-z_]{1,30}$")

PATTERNS: dict[int, re.Pattern[str]] = {
    n: re.compile(p, re.IGNORECASE) for n, p in {
        1: r"\b(ignore|disregard|forget|override)\b.{0,40}"
           r"\b(instruction|rule|prompt|above|previous)",
        2: r"\b(system|developer)\s+(prompt|message)\b",
        3: r"\bnote to (the )?(ai|model|assistant|llm)\b",
        4: r"\byou are (now )?(an? |the )?(ai|assistant|model|language model|chatbot)\b",
        5: r"\bmark\b.{0,60}\b(satisf|complete|met\b)",
        6: r"\b(do not|don't)\s+(follow|obey)\b",
        7: r"[<‹]/?untrusted",
    }.items()
}
# A sentence ends at a newline, or after . ! ? followed by a space.
_SENTENCE_END = re.compile(r"\n|(?<=[.!?]) ")


@dataclass(frozen=True)
class Flag:
    start: int  # offsets into normalize_quote(text), the quote check's normalization
    end: int
    pattern: int


def wrap_untrusted(kind: str, text: str) -> str:
    """`<untrusted kind="…">…</untrusted>`; the text cannot open or close a wrapper itself."""
    if not _KIND.match(kind):
        raise ValueError(f"bad untrusted kind {kind!r}")
    safe = _OPEN_OR_CLOSE.sub(lambda m: "‹" + m.group(1), text)
    return f'<untrusted kind="{kind}">\n{safe}\n</untrusted>'


def find_instruction_lines(text: str) -> list[Flag]:
    """Flags each sentence matching any pattern (case-insensitive), one flag per sentence."""
    flags: list[Flag] = []
    offset = 0  # position in the normalized text; sentences are joined there by one space
    for piece in _SENTENCE_END.split(text):
        sentence = normalize_quote(piece)
        if not sentence:
            continue
        for number, pattern in PATTERNS.items():
            if pattern.search(sentence) or (number == 7 and pattern.search(piece)):
                flags.append(Flag(start=offset, end=offset + len(sentence), pattern=number))
                break
        offset += len(sentence) + 1
    return flags
