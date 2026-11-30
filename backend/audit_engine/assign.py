"""Which counted course goes to which node, in one scenario.

docs/spec.md, Program rules → Assigning courses to requirements. A course counts toward at most one
node; the search maximizes the Goal and is deterministic:

- Courses are taken in order (primary code, term, course_id). Each course tries its eligible nodes
  in depth-first `order`, then "left free".
- The first assignment found with the best Goal wins. So among equally good assignments, earlier
  courses go to earlier nodes (the spec's tie-break).

Only `course` and `from_set` nodes take courses; a `credits` node counts its children's. Each
complete assignment is then finished the same way before it is scored:

1. **Takes every eligible course:** a set node (a `from_set` with minimums, or a `credits` node)
   that is not met takes every free course it is eligible for.
2. **No course it does not need:** a met set node gives back, latest code first, every course it
   stays met without.

Branch and bound. For each node, the bound computes its *residual need*: the fewest more courses
that could make it met, using only courses that are undecided (or free, for set nodes). Each course
fills one node, so with r courses left a node with need > r cannot be met; top-level requirements
have disjoint subtrees, so only those whose needs fit in r together can; and at most r more
`course` nodes can be filled. Constraints that depend on the assignment count as met in the bound.
That is an upper bound on the Goal, and a branch whose bound is not better than the best is cut.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from audit_engine.record import Scenario, Unit, grade_counts
from audit_engine.rules import AllOfNode, CourseNode, CreditsNode, FromSetNode, ManualNode, NOfNode
from audit_engine.tree import Evaluation, Tree, UnsupportedFeature, evaluate

Goal = tuple[int, int, int]
INF = math.inf
# Scores the constraints for a finished assignment (assigned units) → number met.
ConstraintScore = Callable[[list[Unit]], int]


def eligible_leaves(tree: Tree, unit: Unit, scenario: Scenario, letter_only: bool) -> list[str]:
    """The nodes this course could be assigned to, depth-first."""
    out = []
    grade = unit.entry.grade
    for leaf in tree.leaves:
        n = tree.nodes[leaf]
        if isinstance(n, CourseNode):
            fits = n.code in unit.codes
        else:
            assert isinstance(n, FromSetNode)
            fits = tree.sets.contains(n.set, unit.codes)
        if fits and grade_counts(grade, scenario, tree.min_grade[leaf], letter_only):
            out.append(leaf)
    return out


def _owner(tree: Tree, leaf: str) -> str | None:
    """The set node whose minimums decide how many courses this leaf may take, if any."""
    n = tree.nodes[leaf]
    if isinstance(n, FromSetNode) and (n.min_courses is not None or n.min_credits is not None):
        return leaf
    up = tree.path[leaf]
    if len(up) > 1 and isinstance(tree.nodes[up[1]], CreditsNode):
        return up[1]
    return None


class _Search:
    def __init__(
        self, tree: Tree, units: list[Unit], scenario: Scenario, letter_only: bool,
        constraints: ConstraintScore, constraints_bound: int,
    ):
        self.tree, self.units, self.scenario = tree, units, scenario
        self.constraints, self.constraints_bound = constraints, constraints_bound
        self.options = [eligible_leaves(tree, u, scenario, letter_only) for u in units]
        self.contested = [i for i, o in enumerate(self.options) if o]
        self.owner = {leaf: _owner(tree, leaf) for leaf in tree.leaves}
        self.eligible_for: dict[str, list[int]] = {leaf: [] for leaf in tree.leaves}
        for i, opts in enumerate(self.options):
            for leaf in opts:
                self.eligible_for[leaf].append(i)
        self.a: dict[str, list[Unit]] = {leaf: [] for leaf in tree.leaves}
        self.where: dict[int, str] = {}  # unit index → leaf
        self.decided = 0  # contested[:decided] are decided
        self.best: tuple[Goal, dict[int, str]] | None = None
        self._plan_bound()
        self.plan_kind = {node_id: kind for node_id, kind, *_ in self.plan}

    # --- rules for adding a course to a leaf ----------------------------------------------

    def can_add(self, leaf: str, i: int) -> bool:
        tree, a, unit = self.tree, self.a, self.units[i]
        if isinstance(tree.nodes[leaf], CourseNode) and a[leaf]:
            return False
        owner = self.owner[leaf]
        if owner is not None and tree.locally_met(owner, a):
            return False  # it would be a course the node does not need
        lim = tree.limit.get(leaf)
        if lim is not None and lim.max_credits is not None:
            if tree.contribution(leaf, a)[1] >= lim.max_credits:
                return False  # wholly over the child's cap: stays free
        for node_id in tree.path[leaf]:
            for cap in tree.nodes[node_id].caps or []:
                if tree.sets.contains(cap.set, unit.codes):
                    used = sum(
                        tree.sets.contains(cap.set, u.codes)
                        for x in tree.leaves_under[node_id] for u in a[x]
                    )
                    if used >= cap.max_courses:
                        return False
        return True

    def _add(self, leaf: str, i: int) -> None:
        self.a[leaf].append(self.units[i])
        self.where[i] = leaf

    def _remove(self, leaf: str, i: int) -> None:
        self.a[leaf].remove(self.units[i])
        del self.where[i]

    # --- finishing and scoring an assignment ----------------------------------------------

    def finish(self) -> tuple[dict[int, str], Goal]:
        """Steps 1 and 2 of the module docstring, then the Goal. Leaves the state unchanged."""
        tree, added = self.tree, []
        free = [i for i in range(len(self.units)) if i not in self.where]
        for leaf in tree.leaves:
            owner = self.owner[leaf]
            if owner is None or tree.locally_met(owner, self.a):
                continue
            for i in free:
                if i not in self.where and leaf in self.options[i] and self.can_add(leaf, i):
                    self._add(leaf, i)
                    added.append((leaf, i))
        removed = []
        for node_id in tree.dfs:
            n = tree.nodes[node_id]
            is_set_node = isinstance(n, CreditsNode) or self.owner.get(node_id) == node_id
            if not is_set_node or not tree.locally_met(node_id, self.a):
                continue
            under = sorted(
                (i for i, leaf in self.where.items() if leaf in tree.leaves_under[node_id]),
                key=lambda i: self.units[i].sort_key(), reverse=True,
            )
            for i in under:
                leaf = self.where[i]
                self._remove(leaf, i)
                if tree.locally_met(node_id, self.a):
                    removed.append((leaf, i))
                else:
                    self._add(leaf, i)
        result = dict(self.where)
        ev = evaluate(tree, self.scenario, self.a)
        goal = ev.goal(tree, self.constraints([self.units[i] for i in result]))
        for leaf, i in removed:
            self._add(leaf, i)
        for leaf, i in reversed(added):
            self._remove(leaf, i)
        return result, goal

    # --- bound ----------------------------------------------------------------------------

    def _plan_bound(self) -> None:
        """Everything about the tree the bound needs, worked out once per search."""
        tree, plan = self.tree, []
        for node_id in reversed(tree.dfs):  # children before parents
            n = tree.nodes[node_id]
            if isinstance(n, CourseNode):
                kind = "course"
            elif isinstance(n, FromSetNode):
                kind = "from_set" if self.owner[node_id] == node_id else "child"
            elif isinstance(n, CreditsNode):
                kind = "credits"
            elif isinstance(n, AllOfNode | NOfNode | ManualNode):
                kind = n.type
            else:  # pragma: no cover - check_supported runs first
                raise UnsupportedFeature(n.type)
            impossible = n.unsure and self.scenario != "R"
            plan.append((node_id, kind, n, tree.children.get(node_id, []), impossible))
        self.plan = plan
        self.course_leaves = [x for x in tree.leaves if isinstance(tree.nodes[x], CourseNode)]
        self.pos = {i: k for k, i in enumerate(self.contested)}
        self.has_set_nodes = tree.has_set_nodes

    def _reach(self, leaf: str) -> tuple[int, float]:
        """How many more courses (and credits) a leaf could still get."""
        set_owned = self.owner[leaf] is not None
        avail = [
            self.units[i].entry.credits for i in self.eligible_for[leaf]
            if self.pos[i] >= self.decided or (set_owned and i not in self.where)
        ]
        if self.plan_kind.get(leaf) == "course":
            return (1, max(avail)) if avail else (0, 0.0)
        return len(avail), sum(avail)

    def bound(self) -> Goal:
        tree, a = self.tree, self.a
        need: dict[str, float] = {}
        for node_id, kind, n, kids, impossible in self.plan:
            if kind == "course":
                r: float = 0 if a[node_id] else 1 if self._reach(node_id)[0] else INF
            elif kind in ("from_set", "child", "credits") and tree.locally_met(node_id, a):
                r = 0
            elif kind == "child":
                r = 1 if self._reach(node_id)[0] else INF
            elif kind == "from_set":
                have_n, have_cr = tree.contribution(node_id, a)
                more_n, more_cr = self._reach(node_id)
                ok = have_n + more_n >= (n.min_courses or 0) and (
                    have_cr + more_cr >= (n.min_credits or 0)
                )
                r = max(1, (n.min_courses or 0) - have_n) if ok else INF
            elif kind == "credits":
                total_n, total_cr, have, ok = 0, 0.0, 0, True
                for c in kids:
                    more_n, more_cr = self._reach(c)
                    cr = sum(u.entry.credits for u in a[c]) + more_cr
                    lim = tree.limit.get(c)
                    if lim is not None and lim.max_credits is not None:
                        cr = min(cr, lim.max_credits)
                    if lim is not None and lim.min_credits is not None and cr < lim.min_credits:
                        ok = False
                    have += len(a[c])
                    total_n, total_cr = total_n + len(a[c]) + more_n, total_cr + cr
                ok = ok and total_n >= (n.min_courses or 0) and total_cr >= n.min_credits
                r = max(1, (n.min_courses or 0) - have) if ok else INF
            elif kind == "all_of":
                r = sum(need[c] for c in kids)
            elif kind == "n_of":
                r = sum(sorted(need[c] for c in kids)[: n.n])
            else:  # manual
                r = 0 if self.scenario == "R" else INF
            need[node_id] = INF if impossible else r

        undecided = len(self.contested) - self.decided
        free = self.decided - len(self.where) if self.has_set_nodes else 0
        left = undecided + free
        top, budget = 0, left
        for r in sorted(need[x] for x in tree.roots):
            if r > budget:
                break
            top, budget = top + 1, budget - r
        possible = [x for x, r in need.items() if r <= left]
        courses = sum(self.plan_kind[x] == "course" for x in possible)
        filled = sum(1 for leaf in self.course_leaves if a[leaf])
        nodes = len(possible) - courses + min(courses, filled + left)
        return (top, self.constraints_bound, nodes)

    # --- search ---------------------------------------------------------------------------

    def run(self) -> dict[int, str]:
        self._search()
        assert self.best is not None
        return self.best[1]

    def _search(self) -> None:
        if self.decided == len(self.contested):
            result, goal = self.finish()
            if self.best is None or goal > self.best[0]:
                self.best = (goal, result)
            return
        if self.best is not None and self.bound() <= self.best[0]:
            return
        i = self.contested[self.decided]
        self.decided += 1
        for leaf in self.options[i]:
            if self.can_add(leaf, i):
                self._add(leaf, i)
                self._search()
                self._remove(leaf, i)
        self._search()  # left free
        self.decided -= 1


def best_assignment(
    tree: Tree,
    units: list[Unit],
    scenario: Scenario,
    letter_grades_only: bool,
    constraints: ConstraintScore = lambda _: 0,
    constraints_bound: int = 0,
) -> tuple[dict[str, list[Unit]], Evaluation]:
    """Returns leaf id → its assigned courses (sorted), and the evaluation of that assignment."""
    chosen = _Search(tree, units, scenario, letter_grades_only, constraints,
                     constraints_bound).run()
    a: dict[str, list[Unit]] = {leaf: [] for leaf in tree.leaves}
    for i, leaf in chosen.items():
        a[leaf].append(units[i])
    for leaf in a:
        a[leaf].sort(key=Unit.sort_key)
    return a, evaluate(tree, scenario, a)
