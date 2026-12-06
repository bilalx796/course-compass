"""Finds sentences that say the student meets a course's prerequisites (docs/spec.md, AI pipeline →
Checking the answer). Only the engine may say so. Standard library only: eval/run_eval.py uses this
too. It matches wording, so it is a backstop for the prompt, not a proof."""

from __future__ import annotations

import re

_REQS = r"(?:pre-?)?requisites?\b"
_CLAIM = re.compile(
    # "you have satisfied the requisites", "you meet all the prerequisites"
    rf"\b(?:satisf(?:y|ied)|meet|met|fulfill(?:ed)?|have (?:all |both )?(?:of )?the)\b"
    rf"(?! no\b)[^.;:,()]{{0,30}}?\b{_REQS}"
    # "the prerequisites are met", "prerequisites have been satisfied"
    rf"|\b{_REQS}[^.;:]{{0,40}}?\b(?:is|are|have been|has been)\s+(?:(?:already|all|both|now)\s+)*"
    r"(?:met|satisfied|fulfilled|complete)\b"
    # "you are eligible to take", "which qualify you to start"
    r"|\b(?:eligible|qualif(?:y|ied|ies)(?: you)?)\s+(?:to (?:take|start|enroll|register)|for)\b",
    re.IGNORECASE)
# Before the claim in its clause, these make it a denial or a condition, not a claim.
_NOT_A_CLAIM = re.compile(r"\b(?:cannot|can not|not|unable|never|whether|once|if|when|assuming|"
                          r"until|after|ineligible)\b|n['’]t\b", re.IGNORECASE)
_CLAUSE_BREAK = re.compile(r"\b(?:but|however|although|though|so)\b|[;:]", re.IGNORECASE)
# Programs, not courses: the audit checks those.
_PROGRAM = re.compile(r"\b(?:declar\w*|certificates?|programs?)\b", re.IGNORECASE)


def claims_prereqs_met(sentence: str) -> bool:
    return bool(_claims(sentence))


_CODE = r"[A-Z][A-Z&]*(?: [A-Z&]+)* \d{3}"
# "for COMP SCI 240", "to take COMP SCI 400 and MATH 340", "for COMP SCI 240, COMP SCI 252"
_TARGETS = re.compile(rf"\b(?:for|to (?:take|start|enroll in|register for))\s+"
                      rf"({_CODE}(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+){_CODE})*)")
_CLAUSE_END = re.compile(r"[;]|\.(?:\s|$)")


def _claims(sentence: str) -> list[re.Match[str]]:
    if _PROGRAM.search(sentence):
        return []
    return [m for m in _CLAIM.finditer(sentence)
            if not _NOT_A_CLAIM.search(_CLAUSE_BREAK.split(sentence[:m.start()])[-1])]


def claimed_codes(sentence: str) -> list[list[str] | None]:
    """For each prerequisite claim in the sentence, the full course codes it is about (the list
    after "for" or "to take" in its clause), or None if it names none (docs/spec.md, Checking the
    answer)."""
    out: list[list[str] | None] = []
    for m in _claims(sentence):
        rest = sentence[m.start():]
        end = _CLAUSE_END.search(rest)
        t = _TARGETS.search(rest[:end.start()] if end else rest)
        out.append(re.findall(_CODE, t.group(1)) if t else None)
    return out


_CONDITIONAL = re.compile(r"\b(?:once|if|when|after|until|assuming)\b", re.IGNORECASE)


def conditional_codes(sentence: str) -> set[str]:
    """Full course codes in a conditional part: a comma part that holds once/if/when/after/until/
    assuming, or that follows one in the same `;` clause ("you can take COMP SCI 400 once you
    finish COMP SCI 300")."""
    out: set[str] = set()
    for clause in sentence.split(";"):
        seen_condition = False
        for part in clause.split(","):
            seen_condition = seen_condition or bool(_CONDITIONAL.search(part))
            if seen_condition:
                out |= set(re.findall(_CODE, part))
    return out
