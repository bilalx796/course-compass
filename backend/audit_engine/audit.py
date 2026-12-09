"""`audit_program` and `discover` (docs/spec.md, Program rules → Engine interface)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from audit_engine.assign import best_assignment
from audit_engine.constraints import Assigned, Constraints, fmt_credits
from audit_engine.models import (
    AssignedCourse,
    ConstraintResult,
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
from audit_engine.rules import (
    CourseNode,
    CreditsNode,
    FromSetNode,
    ManualNode,
    Node,
    NOfNode,
    ProgramDocument,
)
from audit_engine.sets import Sets
from audit_engine.tree import Evaluation, Tree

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


def _more(k: float, unit: str, where: str) -> str:
    """`"1 more credit from X"`, `"2 more credits from X"` (docs/spec.md, Output text)."""
    return f"{fmt_credits(k)} more {unit}{'' if k == 1 else 's'} from {where}"


@dataclass
class _TreeAudit:
    """One node list (requirements or to_declare), assigned and evaluated in all three scenarios."""

    tree: Tree
    evals: dict[Scenario, Evaluation]
    assignments: dict[Scenario, dict[str, list[Unit]]]
    statuses: dict[str, Status]

    @classmethod
    def run(
        cls,
        nodes: list[Node],
        sets: Sets,
        units: dict[Scenario, list[Unit]],
        letter_grades_only: bool,
        score: dict[Scenario, tuple] | None = None,
    ) -> _TreeAudit:
        tree = Tree.build(nodes, sets)
        tree.check_supported()
        evals: dict[Scenario, Evaluation] = {}
        assignments: dict[Scenario, dict[str, list[Unit]]] = {}
        for s in SCENARIOS:
            extra = score[s] if score else ()
            assignments[s], evals[s] = best_assignment(
                tree, units[s], s, letter_grades_only, *extra
            )
        statuses = {i: status_from({s: evals[s].met[i] for s in SCENARIOS}) for i in tree.dfs}
        return cls(tree=tree, evals=evals, assignments=assignments, statuses=statuses)

    def all_top_level_met(self, s: Scenario) -> bool:
        return all(self.evals[s].met[r] for r in self.tree.roots)

    def assigned_units(self, s: Scenario) -> list[Unit]:
        return [u for units in self.assignments[s].values() for u in units]

    def results(self) -> list[NodeResult]:
        return [self._result(i) for i in self.tree.dfs]

    def _result(self, node_id: str) -> NodeResult:
        n = self.tree.nodes[node_id]
        status = self.statuses[node_id]
        shown = self.assignments["P"].get(node_id, [])
        assigned = [
            AssignedCourse(
                course_id=u.entry.course_id,
                code=n.code if isinstance(n, CourseNode) else u.primary_code,
                term=u.entry.term,
                state=u.entry.status,
            )
            for u in shown
        ]
        return NodeResult(
            id=n.id,
            parent=n.parent,
            label=n.label,
            status=status,
            unsure=n.unsure,
            assigned=sorted(assigned, key=lambda a: (a.term, a.code)),
            missing=[] if status in DONE else self._missing(node_id),
            kind=n.type,
            n=n.n if isinstance(n, NOfNode) else None,
            unsure_reason=n.unsure_reason,
            code=n.code if isinstance(n, CourseNode) else None,
        )

    def _missing(self, node_id: str) -> list[str]:
        n, tree = self.tree.nodes[node_id], self.tree
        if isinstance(n, CourseNode):
            return [n.code]
        if isinstance(n, ManualNode):
            return [n.text]
        if not isinstance(n, FromSetNode | CreditsNode):
            return []
        courses, credits, floors = tree.shortfall(node_id, self.assignments["P"])
        where = tree.sets.label(n.set) if isinstance(n, FromSetNode) else n.label
        out = []
        if credits > 0:
            out.append(_more(credits, "credit", where))
        elif courses > 0:
            out.append(_more(courses, "course", where))
        for child, short in floors:
            c = tree.nodes[child]
            out.append(_more(short, "credit",
                             tree.sets.label(c.set) if isinstance(c, FromSetNode) else c.label))
        return out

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
        if isinstance(n, FromSetNode | CreditsNode):
            courses, credits, floors = self.tree.shortfall(node_id, self.assignments["P"])
            by_floor = sum(math.ceil(f / 3) for _, f in floors)
            return max(courses, math.ceil(credits / 3), by_floor), False
        kids = self.tree.children.get(node_id, [])
        open_kids = [c for c in kids if self.statuses[c] not in DONE]
        costs = [(self.remaining(c), isinstance(self.tree.nodes[c], ManualNode)) for c in open_kids]
        if isinstance(n, NOfNode):
            need = max(n.n - (len(kids) - len(open_kids)), 0)
            costs = sorted(costs, key=lambda c: (c[1], c[0][0]))[:need]
        return sum(c[0][0] for c in costs), any(c[0][1] for c in costs)


def _entries(record: list[RecordEntry], s: Scenario) -> list[RecordEntry]:
    return [e for e in record if s != "C" or e.status == "completed"]


def audit_program(
    rules: PublishedRules,
    record: list[RecordEntry],
    catalog: dict[str, CourseFacts],
    declared: list[str],
) -> ProgramAudit:
    doc = rules.document
    if not isinstance(doc, ProgramDocument):
        raise TypeError("audit_program needs a program document")
    for e in record:
        if e.course_id not in catalog:
            raise ValueError(f"no CourseFacts for course_id {e.course_id!r}")

    sets = Sets(doc.course_sets)
    checks = Constraints(doc.constraints, sets, doc.letter_grades_only)
    units = {s: counted_units(record, catalog, s, doc.count_repeats_once) for s in SCENARIOS}

    def met_count(s: Scenario, assigned: list[Unit]) -> int:
        results = checks.check(s, _entries(record, s), units[s], catalog, Assigned.of(assigned))
        return sum(r.met and (not c.unsure or s == "R")
                   for r, c in zip(results, checks.items, strict=True))

    # The bound may count every assignment-dependent constraint as met; the others are fixed.
    score = {}
    for s in SCENARIOS:
        fixed = checks.check(s, _entries(record, s), units[s], catalog, Assigned())
        bound = sum(
            dep or (r.met and (not c.unsure or s == "R"))
            for r, c, dep in zip(fixed, checks.items, checks.depends_on_assignment, strict=True)
        )
        score[s] = ((lambda a, s=s: met_count(s, a)), bound)

    req = _TreeAudit.run(doc.requirements, sets, units, doc.letter_grades_only, score)
    dec = (_TreeAudit.run(doc.to_declare, sets, units, doc.letter_grades_only)
           if doc.to_declare else None)

    per_scenario = {
        s: checks.check(s, _entries(record, s), units[s], catalog,
                        Assigned.of(req.assigned_units(s)))
        for s in SCENARIOS
    }
    constraints = [
        ConstraintResult(
            id=c.id,
            label=c.label,
            status=status_from({s: per_scenario[s][k].met and (not c.unsure or s == "R")
                                for s in SCENARIOS}),
            detail=per_scenario["P"][k].detail,
        )
        for k, c in enumerate(checks.items)
    ]

    # Notes are rules the engine does not check: met only in R, so always Needs review. They are
    # shown and set the flag, but don't count toward the program's status (spec: Statuses).
    note_status = status_from({"C": False, "P": False, "R": True})
    notes = [NoteResult(id=x.id, text=x.text, status=note_status) for x in doc.notes]
    status = status_from({
        s: req.all_top_level_met(s)
        and all(r.met and (not c.unsure or s == "R")
                for r, c in zip(per_scenario[s], checks.items, strict=True))
        for s in SCENARIOS
    })

    top = [req.statuses[r] for r in req.tree.roots]
    remaining, used_manual = 0, False
    for r in req.tree.roots:
        if req.statuses[r] not in DONE:
            count, manual = req.remaining(r)
            remaining += count
            used_manual = used_manual or manual

    flags: set[Flag] = set()
    if used_manual or "needs_review" in top or any(
        x.status == "needs_review" for x in [*notes, *constraints]
    ):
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
        constraints=constraints,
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
    related: bool = False,
) -> Discovery:
    """The close view (X/Y ≥ 0.60), or with `related` every eligible program, 0 of Y included."""
    cards: list[ProgramAudit] = []
    hidden: list[HiddenProgram] = []
    for rules in all_rules:
        doc = rules.document
        if not isinstance(doc, ProgramDocument) or doc.program.declared_name in declared:
            continue
        audit = audit_program(rules, record, catalog, declared)
        if not audit.eligible:
            hidden.append(HiddenProgram(name=audit.name, because=audit.ineligible_because))
        elif related or Fraction(audit.x_of_y.x, audit.x_of_y.y) >= DISCOVERY_THRESHOLD:
            cards.append(audit)
    cards.sort(key=lambda a: (-Fraction(a.x_of_y.x, a.x_of_y.y), a.slug))
    hidden.sort(key=lambda h: h.name)
    return Discovery(cards=cards, hidden=hidden)
