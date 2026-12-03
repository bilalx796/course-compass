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
    if _PROGRAM.search(sentence):
        return False
    return any(not _NOT_A_CLAIM.search(_CLAUSE_BREAK.split(sentence[:m.start()])[-1])
               for m in _CLAIM.finditer(sentence))
