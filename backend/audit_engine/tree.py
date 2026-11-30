"""A flat node list as a tree, and whether each node is met in one scenario.

docs/spec.md, Program rules → Requirement nodes and Statuses.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from audit_engine.record import Scenario, stricter_grade
from audit_engine.rules import AllOfNode, CourseNode, ManualNode, Node, NOfNode

# Node types the engine evaluates so far. The rest come with set nodes and constraints.
SUPPORTED_TYPES = (CourseNode, AllOfNode, NOfNode, ManualNode)


class UnsupportedFeature(NotImplementedError):
    """The document uses a rule feature the engine does not evaluate yet."""


@dataclass
class Tree:
    nodes: dict[str, Node]
    children: dict[str | None, list[str]]  # parent id (None = top level) → child ids by `order`
    dfs: list[str]  # every id, depth-first by `order`
    min_grade: dict[str, str | None] = field(default_factory=dict)  # effective, with ancestors

    @property
    def roots(self) -> list[str]:
        return self.children.get(None, [])

    @classmethod
    def build(cls, nodes: Sequence[Node]) -> Tree:
        by_id = {n.id: n for n in nodes}
        if len(by_id) != len(nodes):
            raise ValueError("duplicate node id")
        children: dict[str | None, list[str]] = {}
        for n in sorted(nodes, key=lambda n: n.order):
            if n.parent is not None and n.parent not in by_id:
                raise ValueError(f"node {n.id!r} has unknown parent {n.parent!r}")
            children.setdefault(n.parent, []).append(n.id)
        tree = cls(nodes=by_id, children=children, dfs=[])

        def walk(node_id: str, inherited: str | None) -> None:
            tree.dfs.append(node_id)
            floor = stricter_grade(inherited, by_id[node_id].min_grade)
            tree.min_grade[node_id] = floor
            for child in children.get(node_id, []):
                walk(child, floor)

        for root in tree.roots:
            walk(root, None)
        if len(tree.dfs) != len(nodes):
            raise ValueError("the node list has a cycle")
        return tree

    def check_supported(self) -> None:
        for n in self.nodes.values():
            if not isinstance(n, SUPPORTED_TYPES):
                raise UnsupportedFeature(f"node type {n.type!r} is not supported yet")
            if n.caps or n.share_with or n.totals_once:
                raise UnsupportedFeature(f"node {n.id!r}: caps, share_with and totals_once")


@dataclass(frozen=True)
class Evaluation:
    raw: dict[str, bool]  # the node's own subtree, ignoring its `unsure`
    met: dict[str, bool]  # with `unsure` applied: never met in C or P

    def top_level_met(self, tree: Tree) -> int:
        return sum(self.met[r] for r in tree.roots)

    def goal(self, tree: Tree, constraints_met: int = 0) -> tuple[int, int, int]:
        """docs/spec.md, Assigning courses → Goal (1–3; the tie-break is the search order)."""
        return (self.top_level_met(tree), constraints_met, sum(self.met.values()))


def evaluate(tree: Tree, scenario: Scenario, filled: Collection[str]) -> Evaluation:
    """`filled`: the course nodes that have a counted course assigned in this scenario."""
    raw: dict[str, bool] = {}
    met: dict[str, bool] = {}
    for node_id in reversed(tree.dfs):  # children before parents
        n = tree.nodes[node_id]
        kids = [met[c] for c in tree.children.get(node_id, [])]
        if isinstance(n, CourseNode):
            r = node_id in filled
        elif isinstance(n, AllOfNode):
            r = all(kids)
        elif isinstance(n, NOfNode):
            r = sum(kids) >= n.n
        elif isinstance(n, ManualNode):
            r = scenario == "R"
        else:  # pragma: no cover - check_supported runs first
            raise UnsupportedFeature(n.type)
        raw[node_id] = r
        met[node_id] = r and (not n.unsure or scenario == "R")
    return Evaluation(raw=raw, met=met)
