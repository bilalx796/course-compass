"""`check_prereqs`: the planner's prerequisite check (docs/spec.md, Program rules → Prerequisites).

Unlike a program, a prerequisite is a check at one point in time: course X planned in term T. Any
attempt that counts satisfies a `course` node; courses are not assigned or consumed.
"""

from __future__ import annotations

from audit_engine.models import (
    AssignedCourse,
    CourseFacts,
    NodeResult,
    PrereqOutcome,
    PrereqResult,
    PublishedRules,
    RecordEntry,
    Status,
)
from audit_engine.record import SCENARIOS, Scenario, Unit, grade_counts
from audit_engine.rules import AllOfNode, CourseNode, ManualNode, NOfNode, PrereqDocument
from audit_engine.sets import Sets
from audit_engine.tree import Tree, evaluate

PREREQ_TYPES = (CourseNode, AllOfNode, NOfNode, ManualNode)
NOTE_ASSUME_UNMET = "(alternatives such as graduate standing are not checked)"
NOTE_NONE_LISTED = "No prerequisites listed"
_OUTCOME: dict[Status, PrereqOutcome] = {
    "satisfied": "met",
    "in_progress": "met_if_planned",
    "needs_review": "needs_review",
    "not_yet": "not_met",
}


def _status(met: dict[Scenario, bool]) -> Status:
    for s, status in (("C", "satisfied"), ("P", "in_progress"), ("R", "needs_review")):
        if met[s]:
            return status  # type: ignore[return-value]
    return "not_yet"


def _counts(entry: RecordEntry, node: CourseNode, floor: str | None, term: int,
            s: Scenario) -> bool:
    """Whether this attempt satisfies a `course` node for course X in `term`, in scenario `s`."""
    t = int(entry.term)
    in_time = t < term or (node.allow_concurrent and t == term)
    if s == "C" and entry.status != "completed":
        return False
    return in_time and grade_counts(entry.grade, s, floor, letter_grades_only=False)


def check_prereqs(
    rules: PublishedRules | None,
    course_id: str,
    term: str,
    record: list[RecordEntry],
    catalog: dict[str, CourseFacts],
) -> PrereqResult:
    if course_id not in catalog:
        raise ValueError(f"no CourseFacts for course_id {course_id!r}")
    for e in record:
        if e.course_id not in catalog:
            raise ValueError(f"no CourseFacts for course_id {e.course_id!r}")

    if not catalog[course_id].has_requisites:
        return PrereqResult(course_id=course_id, term=term, result="none_listed", nodes=[],
                            note=NOTE_NONE_LISTED)
    if rules is None:
        return PrereqResult(course_id=course_id, term=term, result="not_checked", nodes=[],
                            note="")
    doc = rules.document
    if not isinstance(doc, PrereqDocument):
        raise TypeError("check_prereqs needs a prerequisite document")
    if doc.course not in catalog[course_id].codes:
        raise ValueError(f"the document is for {doc.course}, not {course_id!r}")

    tree = Tree.build(doc.nodes, Sets([]))
    for n in tree.nodes.values():
        if not isinstance(n, PREREQ_TYPES) or n.caps or n.share_with or n.totals_once:
            raise ValueError(f"node {n.id!r} is not allowed in a prerequisite document")

    t = int(term)
    others = [e for e in record if e.course_id != course_id]
    assigned: dict[Scenario, dict[str, list[Unit]]] = {}
    evals = {}
    for s in SCENARIOS:
        a: dict[str, list[Unit]] = {}
        for leaf in tree.leaves:
            n = tree.nodes[leaf]
            assert isinstance(n, CourseNode)
            hits = [
                e for e in others
                if n.code in catalog[e.course_id].codes
                and _counts(e, n, tree.min_grade[leaf], t, s)
            ]
            hits.sort(key=lambda e: int(e.term), reverse=True)  # show the latest attempt
            a[leaf] = [Unit(entry=e, codes=tuple(catalog[e.course_id].codes)) for e in hits[:1]]
        assigned[s] = a
        evals[s] = evaluate(tree, s, a)

    statuses = {i: _status({s: evals[s].met[i] for s in SCENARIOS}) for i in tree.dfs}
    overall = _status({s: all(evals[s].met[r] for r in tree.roots) for s in SCENARIOS})
    result = _OUTCOME[overall]

    nodes = []
    for node_id in tree.dfs:
        n = tree.nodes[node_id]
        status = statuses[node_id]
        done = status in ("satisfied", "in_progress")
        shown = assigned["P"].get(node_id, [])
        nodes.append(NodeResult(
            id=n.id, parent=n.parent, label=n.label, status=status, unsure=n.unsure,
            assigned=[AssignedCourse(course_id=u.entry.course_id, code=n.code, term=u.entry.term,
                                     state=u.entry.status) for u in shown]
            if isinstance(n, CourseNode) else [],
            missing=[] if done else [n.code] if isinstance(n, CourseNode)
            else [n.text] if isinstance(n, ManualNode) else [],
            kind=n.type, n=n.n if isinstance(n, NOfNode) else None,
            unsure_reason=n.unsure_reason,
            code=n.code if isinstance(n, CourseNode) else None,
        ))

    assume_unmet = any(isinstance(n, ManualNode) and n.assume_unmet for n in tree.nodes.values())
    note = NOTE_ASSUME_UNMET if assume_unmet and result in ("needs_review", "not_met") else ""
    return PrereqResult(course_id=course_id, term=term, result=result, nodes=nodes, note=note)
