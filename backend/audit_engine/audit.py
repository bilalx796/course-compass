"""`audit_program` and `discover` (docs/spec.md, Program rules → Engine interface)."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from audit_engine.assign import best_assignment
from audit_engine.models import (
    AssignedCourse,
    CourseFacts,
    Discovery,
    Flag,
    HiddenProgram,
    NodeResult,
    NoteResult,
    ProgramAudit,
    PublishedRules,
    RecordEntry,
    Status,
    XOfY,
)
from audit_engine.record import SCENARIOS, Scenario, Unit, counted_units
from audit_engine.rules import CourseNode, ManualNode, Node, NOfNode, ProgramDocument
from audit_engine.tree import Evaluation, Tree, UnsupportedFeature

DISCOVERY_THRESHOLD = Fraction(3, 5)
DONE: frozenset[Status] = frozenset({"satisfied", "in_progress"})


def status_from(met: dict[Scenario, bool]) -> Status:
    """docs/spec.md, Statuses: the first scenario in which the item is met."""
    if met["C"]:
        return "satisfied"
    if met["P"]:
        return "in_progress"
    if met["R"]:
        return "needs_review"
    return "not_yet"


@dataclass
class _TreeAudit:
    """One node list (requirements or to_declare), assigned and evaluated in all three scenarios."""

    tree: Tree
    evals: dict[Scenario, Evaluation]
    shown: dict[str, Unit]  # the P scenario's assignment
    statuses: dict[str, Status]

    @classmethod
    def run(
        cls,
        nodes: list[Node],
        units: dict[Scenario, list[Unit]],
        letter_grades_only: bool,
    ) -> _TreeAudit:
        tree = Tree.build(nodes)
        tree.check_supported()
        evals: dict[Scenario, Evaluation] = {}
        shown: dict[str, Unit] = {}
        for s in SCENARIOS:
            chosen, evals[s] = best_assignment(tree, units[s], s, letter_grades_only)
            if s == "P":
                shown = chosen
        statuses = {i: status_from({s: evals[s].met[i] for s in SCENARIOS}) for i in tree.dfs}
        return cls(tree=tree, evals=evals, shown=shown, statuses=statuses)

    def all_top_level_met(self, s: Scenario) -> bool:
        return all(self.evals[s].met[r] for r in self.tree.roots)

    def results(self) -> list[NodeResult]:
        return [self._result(i) for i in self.tree.dfs]

    def _result(self, node_id: str) -> NodeResult:
        n = self.tree.nodes[node_id]
        status = self.statuses[node_id]
        assigned: list[AssignedCourse] = []
        if node_id in self.shown and isinstance(n, CourseNode):
            e = self.shown[node_id].entry
            assigned = [
                AssignedCourse(course_id=e.course_id, code=n.code, term=e.term, state=e.status)
            ]
        missing: list[str] = []
        if status not in DONE:
            if isinstance(n, CourseNode):
                missing = [n.code]
            elif isinstance(n, ManualNode):
                missing = [n.text]
        return NodeResult(
            id=n.id,
            parent=n.parent,
            label=n.label,
            status=status,
            unsure=n.unsure,
            assigned=sorted(assigned, key=lambda a: (a.term, a.code)),
            missing=missing,
        )

    def remaining(self, node_id: str) -> tuple[int, bool]:
        """Minimum additional courses for a node, and whether a `manual` node was counted on.

        docs/spec.md, Discovery → "About N courses remaining".
        """
        n = self.tree.nodes[node_id]
        if self.evals["P"].raw[node_id]:
            return 0, False
        if isinstance(n, CourseNode):
            return 1, False
        if isinstance(n, ManualNode):
            return 0, True
        open_kids = [c for c in self.tree.children.get(node_id, []) if self.statuses[c] not in DONE]
        costs = [(self.remaining(c), isinstance(self.tree.nodes[c], ManualNode)) for c in open_kids]
        if isinstance(n, NOfNode):
            done = len(self.tree.children.get(node_id, [])) - len(open_kids)
            need = max(n.n - done, 0)
            costs = sorted(costs, key=lambda c: (c[1], c[0][0]))[:need]
        return sum(c[0][0] for c in costs), any(c[0][1] for c in costs)


def _check_supported(doc: ProgramDocument) -> None:
    if doc.constraints:
        raise UnsupportedFeature("constraints are not supported yet")


def audit_program(
    rules: PublishedRules,
    record: list[RecordEntry],
    catalog: dict[str, CourseFacts],
    declared: list[str],
) -> ProgramAudit:
    doc = rules.document
    if not isinstance(doc, ProgramDocument):
        raise TypeError("audit_program needs a program document")
    _check_supported(doc)

    units = {s: counted_units(record, catalog, s, doc.count_repeats_once) for s in SCENARIOS}
    req = _TreeAudit.run(doc.requirements, units, doc.letter_grades_only)
    dec = _TreeAudit.run(doc.to_declare, units, doc.letter_grades_only) if doc.to_declare else None

    # Notes are rules the engine does not check: met only in R, so always Needs review.
    note_status = status_from({"C": False, "P": False, "R": True})
    notes = [NoteResult(id=x.id, text=x.text, status=note_status) for x in doc.notes]
    status = status_from(
        {s: req.all_top_level_met(s) and (not doc.notes or s == "R") for s in SCENARIOS}
    )

    top = [req.statuses[r] for r in req.tree.roots]
    remaining, used_manual = 0, False
    for r in req.tree.roots:
        if req.statuses[r] not in DONE:
            count, manual = req.remaining(r)
            remaining += count
            used_manual = used_manual or manual

    flags: set[Flag] = set()
    if used_manual or "needs_review" in top or any(x.status == "needs_review" for x in notes):
        flags.add("needs_review")
    flags.add("sharing_disclaimer" if doc.program.type == "certificate"
              else "degree_requirements_not_checked")

    excluded_by = [name for name in doc.eligibility.not_with if name in declared]
    return ProgramAudit(
        slug=doc.program.slug,
        name=doc.program.name,
        catalog_year=doc.program.catalog_year,
        status=status,
        eligible=not excluded_by,
        ineligible_because=excluded_by,
        requirements=req.results(),
        constraints=[],
        notes=notes,
        to_declare=dec.results() if dec else [],
        to_declare_status=(
            status_from({s: dec.all_top_level_met(s) for s in SCENARIOS}) if dec else None
        ),
        x_of_y=XOfY(x=sum(st in DONE for st in top), y=len(top)),
        courses_remaining=remaining,
        flags=sorted(flags),
    )


def discover(
    all_rules: list[PublishedRules],
    record: list[RecordEntry],
    catalog: dict[str, CourseFacts],
    declared: list[str],
) -> Discovery:
    cards: list[ProgramAudit] = []
    hidden: list[HiddenProgram] = []
    for rules in all_rules:
        doc = rules.document
        if not isinstance(doc, ProgramDocument) or doc.program.declared_name in declared:
            continue
        audit = audit_program(rules, record, catalog, declared)
        if not audit.eligible:
            hidden.append(HiddenProgram(name=audit.name, because=audit.ineligible_because))
        elif Fraction(audit.x_of_y.x, audit.x_of_y.y) >= DISCOVERY_THRESHOLD:
            cards.append(audit)
    cards.sort(key=lambda a: (-Fraction(a.x_of_y.x, a.x_of_y.y), a.slug))
    hidden.sort(key=lambda h: h.name)
    return Discovery(cards=cards, hidden=hidden)
