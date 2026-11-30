"""Which counted course goes to which node, in one scenario.

docs/spec.md, Program rules → Assigning courses to requirements. A course counts toward at most one
node; the search maximizes the Goal and is deterministic:

- Courses are taken in order (primary code, term, course_id). Each course tries its eligible nodes
  in depth-first `order`, then "left free".
- The first assignment found with the best Goal wins. So among equally good assignments, earlier
  courses go to earlier nodes (the spec's tie-break).

Branch and bound. For each node, the bound computes its *residual need*: the fewest more courses
that would make it met, using only nodes some undecided course could still fill. Each course fills
one node, so with r courses left:

- a node with residual need > r cannot become met;
- top-level requirements have disjoint subtrees, so only those whose needs fit in r together can;
- at most r more `course` nodes can be filled.

That is an upper bound on the Goal, and a branch whose bound is not better than the best found is
cut. Set nodes and constraints through "assigned" will need to extend it.
"""

from __future__ import annotations

import math

from audit_engine.record import Scenario, Unit, grade_counts
from audit_engine.rules import AllOfNode, CourseNode, ManualNode, NOfNode
from audit_engine.tree import Evaluation, Tree, UnsupportedFeature, evaluate

Goal = tuple[int, int, int]
INF = math.inf


def _bound(
    tree: Tree, scenario: Scenario, filled: set[str], reachable: set[str], left: int
) -> Goal:
    need: dict[str, float] = {}
    for node_id in reversed(tree.dfs):  # children before parents
        n = tree.nodes[node_id]
        kids = sorted(need[c] for c in tree.children.get(node_id, []))
        if isinstance(n, CourseNode):
            r = 0 if node_id in filled else 1 if node_id in reachable else INF
        elif isinstance(n, AllOfNode):
            r = sum(kids)
        elif isinstance(n, NOfNode):
            r = sum(kids[: n.n])
        elif isinstance(n, ManualNode):
            r = 0 if scenario == "R" else INF
        else:  # pragma: no cover - check_supported runs first
            raise UnsupportedFeature(n.type)
        need[node_id] = INF if n.unsure and scenario != "R" else r

    top, budget = 0, left
    for r in sorted(need[x] for x in tree.roots):
        if r > budget:
            break
        top, budget = top + 1, budget - r
    possible = [x for x, r in need.items() if r <= left]
    courses = sum(isinstance(tree.nodes[x], CourseNode) for x in possible)
    nodes = len(possible) - courses + min(courses, len(filled) + left)
    return (top, 0, nodes)


def eligible_nodes(
    tree: Tree, unit: Unit, scenario: Scenario, letter_grades_only: bool
) -> list[str]:
    """The nodes this course could be assigned to, depth-first."""
    out = []
    grade = unit.entry.grade
    for node_id in tree.dfs:
        n = tree.nodes[node_id]
        if (
            isinstance(n, CourseNode)
            and n.code in unit.codes
            and grade_counts(grade, scenario, tree.min_grade[node_id], letter_grades_only)
        ):
            out.append(node_id)
    return out


def best_assignment(
    tree: Tree, units: list[Unit], scenario: Scenario, letter_grades_only: bool
) -> tuple[dict[str, Unit], Evaluation]:
    """Returns node id → its assigned course, and the evaluation of that assignment."""
    options = [eligible_nodes(tree, u, scenario, letter_grades_only) for u in units]
    contested = [i for i, o in enumerate(options) if o]
    # reachable[k]: every node some course from contested[k:] could fill.
    reachable: list[set[str]] = [set() for _ in range(len(contested) + 1)]
    for k in range(len(contested) - 1, -1, -1):
        reachable[k] = reachable[k + 1] | set(options[contested[k]])

    filled: dict[str, int] = {}  # node id → unit index
    best: tuple[Goal, dict[str, int]] | None = None

    def search(k: int) -> None:
        nonlocal best
        if k == len(contested):
            goal = evaluate(tree, scenario, filled.keys()).goal(tree)
            if best is None or goal > best[0]:
                best = (goal, dict(filled))
            return
        left = len(contested) - k
        bound = _bound(tree, scenario, set(filled), reachable[k], left)
        if best is not None and bound <= best[0]:
            return
        i = contested[k]
        for node_id in options[i]:
            if node_id not in filled:
                filled[node_id] = i
                search(k + 1)
                del filled[node_id]
        search(k + 1)  # left free

    search(0)
    assert best is not None
    chosen = {node_id: units[i] for node_id, i in best[1].items()}
    return chosen, evaluate(tree, scenario, chosen.keys())
