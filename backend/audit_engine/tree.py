"""A flat node list as a tree, and whether each node is met in one scenario.

docs/spec.md, Program rules → Requirement nodes, Credits nodes and Statuses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from audit_engine.record import Scenario, Unit, stricter_grade
from audit_engine.rules import (
    AllOfNode,
    ChildLimit,
    CourseNode,
    CreditsNode,
    FromSetNode,
    ManualNode,
    Node,
    NOfNode,
)
from audit_engine.sets import Sets

# Node types the engine evaluates so far. `pool` comes last (docs/spec.md, Scope).
SUPPORTED_TYPES = (CourseNode, AllOfNode, NOfNode, ManualNode, FromSetNode, CreditsNode)

# Leaf node id → the courses assigned to it. Only `course` and `from_set` nodes take courses.
Assignment = Mapping[str, Sequence[Unit]]


class UnsupportedFeature(NotImplementedError):
    """The document uses a rule feature the engine does not evaluate yet."""


def _sum(xs: Sequence[float]) -> float:
    return round(sum(xs), 6)  # credits such as 1.5 add up without float noise


@dataclass
class Tree:
    nodes: dict[str, Node]
    children: dict[str | None, list[str]]  # parent id (None = top level) → child ids by `order`
    sets: Sets
    dfs: list[str] = field(default_factory=list)  # every id, depth-first by `order`
    min_grade: dict[str, str | None] = field(default_factory=dict)  # effective, with ancestors
    path: dict[str, list[str]] = field(default_factory=dict)  # the node, then its ancestors
    leaves: list[str] = field(default_factory=list)  # course and from_set nodes, depth-first
    leaves_under: dict[str, list[str]] = field(default_factory=dict)
    limit: dict[str, ChildLimit] = field(default_factory=dict)  # child of a credits node

    @property
    def roots(self) -> list[str]:
        return self.children.get(None, [])

    @property
    def has_set_nodes(self) -> bool:
        return any(isinstance(n, FromSetNode | CreditsNode) for n in self.nodes.values())

    @classmethod
    def build(cls, nodes: Sequence[Node], sets: Sets) -> Tree:
        by_id = {n.id: n for n in nodes}
        if len(by_id) != len(nodes):
            raise ValueError("duplicate node id")
        children: dict[str | None, list[str]] = {}
        for n in sorted(nodes, key=lambda n: n.order):
            if n.parent is not None and n.parent not in by_id:
                raise ValueError(f"node {n.id!r} has unknown parent {n.parent!r}")
            children.setdefault(n.parent, []).append(n.id)
        tree = cls(nodes=by_id, children=children, sets=sets)

        def walk(node_id: str, inherited: str | None, up: list[str]) -> list[str]:
            n = by_id[node_id]
            tree.dfs.append(node_id)
            tree.path[node_id] = [node_id, *up]
            floor = stricter_grade(inherited, n.min_grade)
            tree.min_grade[node_id] = floor
            if isinstance(n, CourseNode | FromSetNode):
                tree.leaves.append(node_id)
                under = [node_id]
            else:
                under = []
            if isinstance(n, CreditsNode):
                for lim in n.child_limits:
                    tree.limit[lim.child] = lim
            for child in children.get(node_id, []):
                under += walk(child, floor, tree.path[node_id])
            tree.leaves_under[node_id] = under
            return under

        for root in tree.roots:
            walk(root, None, [])
        if len(tree.dfs) != len(nodes):
            raise ValueError("the node list has a cycle")
        return tree

    def check_supported(self) -> None:
        for n in self.nodes.values():
            if not isinstance(n, SUPPORTED_TYPES):
                raise UnsupportedFeature(f"node type {n.type!r} is not supported yet")
            if n.share_with or n.totals_once:
                raise UnsupportedFeature(f"node {n.id!r}: share_with and totals_once")
            set_ids = [c.set for c in n.caps or []]
            if isinstance(n, FromSetNode):
                set_ids.append(n.set)
            for s in set_ids:
                if self.sets.uses_assigned(s):
                    raise UnsupportedFeature(f"node {n.id!r}: a node set cannot use 'assigned'")

    # --- set and credits progress ---------------------------------------------------------

    def contribution(self, leaf: str, a: Assignment) -> tuple[int, float]:
        """(courses, counted credits) a leaf gives its parent; `max_credits` caps the credits."""
        units = a.get(leaf, ())
        credits = _sum([u.entry.credits for u in units])
        lim = self.limit.get(leaf)
        if lim is not None and lim.max_credits is not None:
            credits = min(credits, lim.max_credits)
        return len(units), credits

    def shortfall(self, node_id: str, a: Assignment) -> tuple[int, float, list[tuple[str, float]]]:
        """For a from_set or credits node: (courses short, credits short, [(child, floor short)]).
        """
        n = self.nodes[node_id]
        if isinstance(n, FromSetNode):
            courses, credits = self.contribution(node_id, a)
            lim = self.limit.get(node_id)
            if n.min_courses is None and n.min_credits is None:  # a credits node's child
                if lim is not None and lim.min_credits is not None:
                    return 0, max(round(lim.min_credits - credits, 6), 0), []
                return max(1 - courses, 0), 0, []
            return (
                max((n.min_courses or 0) - courses, 0),
                max(round((n.min_credits or 0) - credits, 6), 0),
                [],
            )
        assert isinstance(n, CreditsNode)
        parts = {c: self.contribution(c, a) for c in self.children.get(node_id, [])}
        courses = sum(p[0] for p in parts.values())
        credits = _sum([p[1] for p in parts.values()])
        floors = []
        for lim in n.child_limits:
            if lim.min_credits is not None:
                short = round(lim.min_credits - parts.get(lim.child, (0, 0.0))[1], 6)
                if short > 0:
                    floors.append((lim.child, short))
        return (
            max((n.min_courses or 0) - courses, 0),
            max(round(n.min_credits - credits, 6), 0),
            floors,
        )

    def locally_met(self, node_id: str, a: Assignment) -> bool:
        """A course, from_set or credits node's own rule, from the courses assigned under it."""
        if isinstance(self.nodes[node_id], CourseNode):
            return bool(a.get(node_id))
        courses, credits, floors = self.shortfall(node_id, a)
        return courses == 0 and credits == 0 and not floors


@dataclass(frozen=True)
class Evaluation:
    raw: dict[str, bool]  # the node's own subtree, ignoring its `unsure`
    met: dict[str, bool]  # with `unsure` applied: never met in C or P

    def top_level_met(self, tree: Tree) -> int:
        return sum(self.met[r] for r in tree.roots)

    def goal(self, tree: Tree, constraints_met: int = 0) -> tuple[int, int, int]:
        """docs/spec.md, Assigning courses → Goal (1–3; the tie-break is the search order)."""
        return (self.top_level_met(tree), constraints_met, sum(self.met.values()))


def evaluate(tree: Tree, scenario: Scenario, a: Assignment) -> Evaluation:
    raw: dict[str, bool] = {}
    met: dict[str, bool] = {}
    for node_id in reversed(tree.dfs):  # children before parents
        n = tree.nodes[node_id]
        kids = [met[c] for c in tree.children.get(node_id, [])]
        if isinstance(n, CourseNode | FromSetNode | CreditsNode):
            r = tree.locally_met(node_id, a)
        elif isinstance(n, AllOfNode):
            r = all(kids)
        elif isinstance(n, NOfNode):
            r = sum(kids) >= n.n
        elif isinstance(n, ManualNode):
            # assume_unmet (prerequisites only): not met even in R, so never guessed "met".
            r = scenario == "R" and not n.assume_unmet
        else:  # pragma: no cover - check_supported runs first
            raise UnsupportedFeature(n.type)
        raw[node_id] = r
        met[node_id] = r and (not n.unsure or scenario == "R")
    return Evaluation(raw=raw, met=met)
