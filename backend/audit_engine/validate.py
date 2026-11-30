"""Checks every draft before an admin can approve it (docs/spec.md, Program rules → Validation).

Pure code: course lookups come in through `resolve`, so this never touches the database. Steps,
in the spec's order: 1 shape, 2 tree, 3 references, 4 courses, 5 quotes, 6 unsure (enforced by the
shape models), 7 supported features, 8 test audit.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Collection, Iterator
from typing import Any, Literal

import pydantic

from audit_engine.models import Check, CourseFacts, PublishedRules, RecordEntry, ValidationError
from audit_engine.rules import (
    AllOfNode,
    CourseNode,
    CreditsNode,
    FromSetNode,
    ManualNode,
    Node,
    NOfNode,
    PoolNode,
    PrereqDocument,
    ProgramDocument,
    TotalsConstraint,
)
from audit_engine.sets import ASSIGNED, split_code

Resolve = Callable[[str], str | Literal["inactive"] | None]

NEEDS_CHILDREN = (AllOfNode, NOfNode, CreditsNode)
PREREQ_TYPES = (CourseNode, AllOfNode, NOfNode, ManualNode)
TEST_TERM = "1272"
_TAGS = {"course", "all_of", "n_of", "credits", "from_set", "pool", "manual", "gpa", "totals"}
_FOLD = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',  # curly quotes
    "\u2013": "-", "\u2014": "-",  # en and em dashes
    "\u00a0": " ",  # non-breaking space
})


def normalize_quote(s: str) -> str:
    """Step 5: NFKC, curly quotes and dashes folded, whitespace collapsed; case kept."""
    return " ".join(unicodedata.normalize("NFKC", s).translate(_FOLD).split())


def _where(loc: tuple[Any, ...]) -> str:
    out, after_index = "", False
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
            after_index = True
            continue
        if after_index and part in _TAGS:  # the discriminator Pydantic adds to the path
            after_index = False
            continue
        out += f".{part}" if out else str(part)
        after_index = False
    return out


class _Errors(list[ValidationError]):
    def add(self, check: Check, where: str, message: str) -> None:
        self.append(ValidationError(check=check, where=where, message=message))


def validate(
    document: Any,
    source_text: str,
    resolve: Resolve,
    subjects: Collection[str],
    program_names: Collection[str],
) -> list[ValidationError]:
    errors = _Errors()

    # 1. Shape -------------------------------------------------------------------------------
    kind = document.get("kind") if isinstance(document, dict) else None
    model = {"program": ProgramDocument, "prereq": PrereqDocument}.get(kind)  # type: ignore[arg-type]
    if model is None:
        errors.add("shape", "kind", 'kind must be "program" or "prereq"')
        return errors
    try:
        doc = model.model_validate(document)
    except pydantic.ValidationError as exc:
        for e in exc.errors():
            errors.add("shape", _where(e["loc"]), e["msg"])
        return errors

    lists = _node_lists(doc)
    seen: dict[str, str] = {}
    for where, item_id in _all_ids(doc):
        if item_id in seen:
            errors.add("shape", where, f"id {item_id!r} is already used at {seen[item_id]}")
        else:
            seen[item_id] = where

    # 2. Tree --------------------------------------------------------------------------------
    for name, nodes in lists.items():
        _check_tree(errors, name, nodes, doc)

    # 3. References --------------------------------------------------------------------------
    if isinstance(doc, ProgramDocument):
        _check_references(errors, doc, subjects, program_names)

    # 4. Courses -----------------------------------------------------------------------------
    for where, code in _codes_to_resolve(doc):
        found = resolve(code)
        if found == "inactive":
            errors.add("inactive_course", where, f"{code}: inactive course")
        elif found is None:
            parts = split_code(code)
            if parts is not None and parts[0] in subjects:
                errors.add("courses", where, f"{code}: course not in catalog — re-run fetch")
            else:
                errors.add("courses", where, f"{code}: course not in catalog — add it to "
                                             "extra_courses.json and re-run fetch")

    # 5. Quotes ------------------------------------------------------------------------------
    if not source_text.strip():
        errors.add("quotes", "", "source text is required")
    source = normalize_quote(source_text)
    for where, quote in _quotes(doc):
        if normalize_quote(quote) not in source:
            errors.add("quotes", where, "source_quote does not appear in the source text")

    # 7. Supported features ------------------------------------------------------------------
    if isinstance(doc, ProgramDocument):
        _check_supported(errors, doc)

    # 8. Test audit (only when nothing else is wrong, so the engine gets a sound document) ---
    if all(e.check == "inactive_course" for e in errors):
        _test_audit(errors, doc, resolve)
    return list(errors)


# --- helpers --------------------------------------------------------------------------------


def _node_lists(doc: ProgramDocument | PrereqDocument) -> dict[str, list[Node]]:
    if isinstance(doc, PrereqDocument):
        return {"nodes": doc.nodes}
    return {"requirements": doc.requirements, "to_declare": doc.to_declare}


def _all_ids(doc: ProgramDocument | PrereqDocument) -> Iterator[tuple[str, str]]:
    for name, nodes in _node_lists(doc).items():
        for i, n in enumerate(nodes):
            yield f"{name}[{i}].id", n.id
    if isinstance(doc, ProgramDocument):
        for field in ("course_sets", "constraints", "notes"):
            for i, item in enumerate(getattr(doc, field)):
                yield f"{field}[{i}].id", item.id


def _check_tree(errors: _Errors, name: str, nodes: list[Node],
                doc: ProgramDocument | PrereqDocument) -> None:
    prereq = isinstance(doc, PrereqDocument)
    by_id = {n.id: n for n in nodes}
    index = {n.id: i for i, n in enumerate(nodes)}
    children: dict[str | None, list[Node]] = {}
    for i, n in enumerate(nodes):
        if n.parent is not None and n.parent not in by_id:
            errors.add("tree", f"{name}[{i}].parent", f"parent {n.parent!r} is not in {name}")
            continue
        children.setdefault(n.parent, []).append(n)
    if name != "to_declare" and not children.get(None):
        errors.add("tree", name, "needs at least one top-level node (parent: null)")

    # Cycles: walking up from any node must reach the top.
    for n in nodes:
        up, steps = n, 0
        while up.parent is not None and up.parent in by_id and steps <= len(nodes):
            up, steps = by_id[up.parent], steps + 1
        if steps > len(nodes):
            errors.add("tree", f"{name}[{index[n.id]}].parent", "parents form a cycle")
            break

    for parent, kids in children.items():
        orders = [k.order for k in kids]
        if len(orders) != len(set(orders)):
            where = name if parent is None else f"{name}[{index[parent]}]"
            errors.add("shape", where, "order must be unique among siblings")

    for i, n in enumerate(nodes):
        at = f"{name}[{i}]"
        kids = children.get(n.id, [])
        if isinstance(n, NEEDS_CHILDREN):
            if not kids:
                errors.add("tree", at, f"a {n.type} node needs at least one child")
        elif kids:
            errors.add("tree", at, f"a {n.type} node cannot have children")
        if isinstance(n, NOfNode) and kids and n.n > len(kids):
            errors.add("tree", f"{at}.n", f"n is {n.n} but the node has {len(kids)} children")
        parent = by_id.get(n.parent) if n.parent else None
        under_credits = isinstance(parent, CreditsNode)
        if under_credits:
            plain_set = isinstance(n, FromSetNode) and n.min_courses is None \
                and n.min_credits is None
            if not (isinstance(n, CourseNode) or plain_set):
                errors.add("tree", at, "a credits node's children are course nodes or from_set "
                                       "nodes without their own minimums")
        elif isinstance(n, FromSetNode) and n.min_courses is None and n.min_credits is None:
            errors.add("tree", at, "a from_set node needs min_courses or min_credits")
        if isinstance(n, CreditsNode):
            kid_ids = {k.id for k in kids}
            for j, lim in enumerate(n.child_limits):
                if lim.child not in kid_ids:
                    errors.add("tree", f"{at}.child_limits[{j}].child",
                               f"{lim.child!r} is not a child of {n.id!r}")
        if n.share_with:
            if name != "requirements":
                errors.add("tree", f"{at}.share_with", "share_with is only for requirements")
            req_ids = {x.id for x in getattr(doc, "requirements", [])}
            for j, sw in enumerate(n.share_with):
                if sw.node not in req_ids:
                    errors.add("tree", f"{at}.share_with[{j}].node",
                               f"{sw.node!r} is not in requirements")
        if prereq:
            if not isinstance(n, PREREQ_TYPES):
                errors.add("tree", at, f"a {n.type} node is not allowed in a prerequisite "
                                       "document")
            if n.caps or n.share_with or n.totals_once:
                errors.add("tree", at, "caps, share_with and totals_once are not allowed in a "
                                       "prerequisite document")
        else:
            if isinstance(n, CourseNode) and n.allow_concurrent:
                errors.add("tree", f"{at}.allow_concurrent", "only for prerequisite documents")
            if isinstance(n, ManualNode) and n.assume_unmet:
                errors.add("tree", f"{at}.assume_unmet", "only for prerequisite documents")


def _check_references(errors: _Errors, doc: ProgramDocument, subjects: Collection[str],
                      program_names: Collection[str]) -> None:
    sets = {s.id: s for s in doc.course_sets}

    def uses_assigned(set_id: str, seen: frozenset[str] = frozenset()) -> bool:
        if set_id == ASSIGNED:
            return True
        s = sets.get(set_id)
        if s is None or set_id in seen:
            return False
        return any(uses_assigned(m, seen | {set_id}) for m in s.union or [])

    def need_set(where: str, set_id: str, *, nodes_only: bool) -> None:
        if set_id not in sets:
            errors.add("references", where, f"course set {set_id!r} does not exist")
        elif nodes_only and uses_assigned(set_id):
            errors.add("references", where, 'a node\'s course set cannot use "assigned"')

    for name, nodes in _node_lists(doc).items():
        for i, n in enumerate(nodes):
            if isinstance(n, FromSetNode | PoolNode):
                need_set(f"{name}[{i}].set", n.set, nodes_only=True)
            for j, cap in enumerate(n.caps or []):
                need_set(f"{name}[{i}].caps[{j}].set", cap.set, nodes_only=True)
    for i, c in enumerate(doc.constraints):
        if c.set is not None:
            need_set(f"constraints[{i}].set", c.set, nodes_only=False)

    for i, s in enumerate(doc.course_sets):
        for j, member in enumerate(s.union or []):
            if member != ASSIGNED and member not in sets:
                errors.add("references", f"course_sets[{i}].union[{j}]",
                           f"course set {member!r} does not exist")
        if s.filter is not None:
            for j, subject in enumerate(s.filter.subjects):
                if subject not in subjects:
                    errors.add("references", f"course_sets[{i}].filter.subjects[{j}]",
                               f"{subject!r} is not a subject in subjects.json")

    # Union cycles: depth-first search over set ids.
    state: dict[str, str] = {}

    def visit(set_id: str) -> bool:
        if state.get(set_id) == "open":
            return True
        if state.get(set_id) == "done" or set_id not in sets:
            return False
        state[set_id] = "open"
        cyclic = any(visit(m) for m in sets[set_id].union or [])
        state[set_id] = "done"
        return cyclic

    for i, s in enumerate(doc.course_sets):
        if visit(s.id):
            errors.add("references", f"course_sets[{i}].union", "course set unions form a cycle")
            break

    if doc.program.declared_name not in program_names:
        errors.add("references", "program.declared_name",
                   f"{doc.program.declared_name!r} is not in program_names.json")
    for j, name in enumerate(doc.eligibility.not_with):
        if name not in program_names:
            errors.add("references", f"eligibility.not_with[{j}]",
                       f"{name!r} is not in program_names.json")


def _codes_to_resolve(doc: ProgramDocument | PrereqDocument) -> Iterator[tuple[str, str]]:
    if isinstance(doc, PrereqDocument):
        yield "course", doc.course
    for name, nodes in _node_lists(doc).items():
        for i, n in enumerate(nodes):
            if isinstance(n, CourseNode):
                yield f"{name}[{i}].code", n.code
            for j, sw in enumerate(n.share_with or []):
                for k, code in enumerate(sw.courses):
                    yield f"{name}[{i}].share_with[{j}].courses[{k}]", code
    if isinstance(doc, ProgramDocument):
        for i, s in enumerate(doc.course_sets):
            for j, code in enumerate(s.courses or []):
                yield f"course_sets[{i}].courses[{j}]", code
            for j, code in enumerate(s.filter.exclude if s.filter else []):
                yield f"course_sets[{i}].filter.exclude[{j}]", code
        for j, code in enumerate(doc.count_repeats_once):
            yield f"count_repeats_once[{j}]", code


def named_codes(doc: ProgramDocument) -> list[str]:
    """Courses *named* in a program document (docs/spec.md, Program document format): course
    nodes, set `courses` lists and `share_with.courses`; not filters or count_repeats_once."""
    out: list[str] = []
    for nodes in (doc.requirements, doc.to_declare):
        for n in nodes:
            if isinstance(n, CourseNode):
                out.append(n.code)
            for sw in n.share_with or []:
                out.extend(sw.courses)
    for s in doc.course_sets:
        out.extend(s.courses or [])
    return list(dict.fromkeys(out))


def _quotes(doc: ProgramDocument | PrereqDocument) -> Iterator[tuple[str, str]]:
    for name, nodes in _node_lists(doc).items():
        for i, n in enumerate(nodes):
            yield f"{name}[{i}].source_quote", n.source_quote
    if isinstance(doc, ProgramDocument):
        for field in ("course_sets", "constraints", "notes"):
            for i, item in enumerate(getattr(doc, field)):
                yield f"{field}[{i}].source_quote", item.source_quote


def _check_supported(errors: _Errors, doc: ProgramDocument) -> None:
    def no(where: str, what: str) -> None:
        errors.add("supported", where, f"{what} is not supported yet")

    if doc.max_shared_credits is not None:
        no("max_shared_credits", "a non-null max_shared_credits")
    for name, nodes in _node_lists(doc).items():
        for i, n in enumerate(nodes):
            if isinstance(n, PoolNode):
                no(f"{name}[{i}]", "a pool node")
            if n.share_with:
                no(f"{name}[{i}].share_with", "share_with")
            if n.totals_once:
                no(f"{name}[{i}].totals_once", "totals_once")
    for i, c in enumerate(doc.constraints):
        if isinstance(c, TotalsConstraint):
            no(f"constraints[{i}]", "a totals constraint")


def _test_audit(errors: _Errors, doc: ProgramDocument | PrereqDocument,
                resolve: Resolve) -> None:
    from audit_engine.audit import audit_program  # here, to keep imports one-way
    from audit_engine.prereqs import check_prereqs

    def course_id(code: str) -> str:
        found = resolve(code)
        return found if isinstance(found, str) and found != "inactive" else f"code:{code}"

    rules = PublishedRules(document=doc, version=1)
    try:
        if isinstance(doc, PrereqDocument):
            x = course_id(doc.course)
            facts = {x: CourseFacts(course_id=x, codes=[doc.course], repeatable=False,
                                    credits_min=3, credits_max=3, has_requisites=True)}
            result = check_prereqs(rules, x, "1274", [], facts)
            if result.result == "met":
                errors.add("test_audit", "", 'an empty record gives "met"')
            return

        empty = audit_program(rules, [], {}, [])
        for n in empty.requirements:
            if n.parent is None and n.status == "satisfied":
                errors.add("test_audit", "", f"an empty record satisfies {n.id!r}")

        codes_by_id: dict[str, list[str]] = {}
        for code in named_codes(doc):
            codes_by_id.setdefault(course_id(code), []).append(code)
        catalog = {
            cid: CourseFacts(course_id=cid, codes=codes, repeatable=False, credits_min=3,
                             credits_max=3, has_requisites=False)
            for cid, codes in codes_by_id.items()
        }
        record = [RecordEntry(course_id=cid, term=TEST_TERM, status="completed", grade="A",
                              credits=3, at_uw=True) for cid in catalog]
        audit_program(rules, record, catalog, [])
    except Exception as exc:  # the test audit must never crash the review screen
        errors.add("test_audit", "", f"the test audit crashed: {exc}")


# Public names for app.rules_store, which reuses these walks over a document.
node_lists = _node_lists
codes_to_resolve = _codes_to_resolve
