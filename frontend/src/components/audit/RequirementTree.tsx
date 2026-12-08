// The requirement rows (docs/spec.md → Frontend structure → Step 3b → Requirements). The list is
// in the engine's depth-first tree order already; each row is indented by its depth, counted
// through `parent`. Everything shown is the node as sent; the *Required* tag and the
// *Choose N* line come from the node kinds the API sends (Feedback fixes in docs/spec.md).

import { useState, type ReactNode } from "react";
import type { NodeResult } from "../../api/types";
import { formatTerm } from "../../lib/terms";
import { ChevronIcon } from "../Icons";
import { StatusBadge } from "./StatusBadge";

/** The indent stops growing after this depth. */
const MAX_INDENT = 3;

/** A group with more children than this, none of them with children of their own (such as the CS
 * electives' 44 courses), shows them in two columns instead of one long list. */
const TWO_COLUMNS_OVER = 20;

/** A count in brackets at the end of a pick-N label, such as "Software & Hardware (two)": the
 * *Choose N of M* line under the row says it more clearly, so it is not repeated in the label. */
const COUNT_IN_LABEL = /\s*\((?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\)\s*$/i;

function shownLabel(node: NodeResult): string {
  if (node.kind !== "n_of") return node.label;
  return node.label.replace(COUNT_IN_LABEL, "") || node.label;
}

/** *Required* for a course every student must take (inside an all-of group). Choices in a pick-N
 * group get no tag: the group's *Choose N* line says it. A top-level row is a requirement itself. */
function isRequiredCourse(node: NodeResult, byId: Map<string, NodeResult>): boolean {
  const parent = node.parent === null ? undefined : byId.get(node.parent);
  return node.kind === "course" && parent?.kind === "all_of";
}

/** A course inside a group reads *Done* or no badge; a top-level row keeps the requirement words. */
function isCourseRow(node: NodeResult): boolean {
  return node.kind === "course" && node.parent !== null;
}

const SMALL_WORDS = new Set(["a", "an", "and", "as", "at", "for", "in", "of", "on", "or", "the", "to", "with"]);
const ROMAN = /^(i|ii|iii|iv|v|vi)$/i;

/** The catalog stores many titles in capitals: shown in title case, keeping Roman numerals. A title
 * that already has lowercase letters is shown as it is. */
function displayTitle(title: string): string {
  if (title !== title.toUpperCase()) return title;
  return title
    .toLowerCase()
    .split(" ")
    .map((word, i) => {
      if (ROMAN.test(word)) return word.toUpperCase();
      if (i > 0 && SMALL_WORDS.has(word)) return word;
      return word.charAt(0).toUpperCase() + word.slice(1);
    })
    .join(" ");
}

/** One of the choices in a pick-N group. Not taking it is never a gap, so it shows no *Not Yet*. */
function isOption(node: NodeResult, byId: Map<string, NodeResult>): boolean {
  return node.parent !== null && byId.get(node.parent)?.kind === "n_of";
}

/** A pick-N group that is itself one choice inside another pick-N group, such as "COMP SCI 536 or
 * 538" in Software & Hardware: no toggle, an inline count, and "or" between its children. */
function isChoicePair(node: NodeResult, byId: Map<string, NodeResult>): boolean {
  return node.kind === "n_of" && isOption(node, byId);
}

/** The inline count after a choice pair's label. */
function pairNote(n: number, options: number): string {
  return n === 1 ? "(can only choose one)" : `(choose ${n} of these ${options})`;
}

/** The line under a top-level or ordinary pick-N row. */
function chooseLine(n: number, options: number): string {
  const count = options > n ? `Choose ${n} of these ${options}` : `Choose ${n}`;
  return n === 1 ? `${count}: only one is needed.` : `${count}.`;
}

function depths(nodes: NodeResult[]): Map<string, number> {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const out = new Map<string, number>();
  const depthOf = (node: NodeResult, seen: Set<string>): number => {
    const known = out.get(node.id);
    if (known !== undefined) return known;
    const parent = node.parent === null ? undefined : byId.get(node.parent);
    // An unknown parent, or a loop, counts as top level rather than breaking the page.
    const depth = parent && !seen.has(parent.id) ? depthOf(parent, seen.add(node.id)) + 1 : 0;
    out.set(node.id, depth);
    return depth;
  };
  nodes.forEach((node) => depthOf(node, new Set()));
  return out;
}

/** True when a closed row is above this node (walking `parent`, stopping at a loop). */
function underClosed(node: NodeResult, byId: Map<string, NodeResult>, closed: Set<string>): boolean {
  const seen = new Set<string>([node.id]);
  let parentId = node.parent;
  while (parentId !== null && !seen.has(parentId)) {
    if (closed.has(parentId)) return true;
    seen.add(parentId);
    parentId = byId.get(parentId)?.parent ?? null;
  }
  return false;
}

export function RequirementTree({
  nodes,
  action,
  testId,
  collapsible = false,
}: {
  nodes: NodeResult[];
  /** Extra controls for a row, placed just left of its badge (the audit's *Ask the advisor*). */
  action?: (node: NodeResult) => ReactNode;
  testId: string;
  /** Rows with children get an open / close toggle, plus *Expand all* and *Collapse all*
   * (Restyle → Collapsing the audit tree). Every row starts open; nothing is saved. */
  collapsible?: boolean;
}) {
  const [closed, setClosed] = useState<Set<string>>(() => new Set());
  const depthById = depths(nodes);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const parents = new Set(nodes.flatMap((node) => (node.parent !== null && byId.has(node.parent) ? [node.parent] : [])));
  const childCount = new Map<string, number>();
  nodes.forEach((node) => {
    if (node.parent !== null) childCount.set(node.parent, (childCount.get(node.parent) ?? 0) + 1);
  });
  // Two-column groups: many children, all leaves (so they sit together in the depth-first order).
  const kidsOf = new Map<string, NodeResult[]>();
  nodes.forEach((node) => {
    if (node.parent !== null) kidsOf.set(node.parent, [...(kidsOf.get(node.parent) ?? []), node]);
  });
  const wide = new Set(
    [...kidsOf].filter(([, kids]) => kids.length > TWO_COLUMNS_OVER && kids.every((k) => !parents.has(k.id))).map(([id]) => id),
  );
  const canCollapse = collapsible && parents.size > 0;
  const toggle = (id: string) =>
    setClosed((before) => {
      const after = new Set(before);
      if (after.has(id)) after.delete(id);
      else after.add(id);
      return after;
    });
  const row = (node: NodeResult, inGrid = false) => {
        const depth = depthById.get(node.id) ?? 0;
        const pair = isChoicePair(node, byId);
        const hasChildren = canCollapse && parents.has(node.id) && !pair;
        const parent = node.parent === null ? undefined : byId.get(node.parent);
        // Inside a choice pair, every child after the first is preceded by "or".
        const orBefore =
          parent !== undefined && isChoicePair(parent, byId) && kidsOf.get(parent.id)?.[0]?.id !== node.id;
        const open = !closed.has(node.id);
        const required = isRequiredCourse(node, byId);
        const options = childCount.get(node.id) ?? 0;
        return (
          <li
            key={node.id}
            className={`req-row${node.parent === null ? " req-top" : ""}${depth > 0 ? " req-nested" : ""}`}
            data-node-id={node.id}
            data-depth={depth}
            hidden={!inGrid && canCollapse && underClosed(node, byId, closed)}
            style={inGrid ? undefined : { marginLeft: `${Math.min(depth, MAX_INDENT) * 20}px` }}
          >
            {orBefore && (
              <p className="req-or" data-testid="choice-or">
                or
              </p>
            )}
            <div className="req-head">
              {hasChildren && (
                <button
                  type="button"
                  className={`btn tree-toggle${open ? "" : " closed"}`}
                  aria-expanded={open}
                  aria-label={`${open ? "Collapse" : "Expand"} ${node.label}`}
                  onClick={() => toggle(node.id)}
                  data-testid="tree-toggle"
                >
                  <ChevronIcon />
                </button>
              )}
              <span className="req-label">
                {node.kind === "course" ? <b>{shownLabel(node)}</b> : shownLabel(node)}
                {node.title && <span className="req-title"> {displayTitle(node.title)}</span>}
                {pair && node.n != null && (
                  <span className="req-title" data-testid="choose-n">
                    {" "}
                    {pairNote(node.n, options)}
                  </span>
                )}
              </span>
              {required && <span className="tag tag-required" data-testid="tag-required">Required</span>}
              {node.unsure && <span className="tag" data-testid="rule-unclear">rule unclear</span>}
              <span className="req-end">
                {action?.(node)}
                <StatusBadge status={node.status} course={isCourseRow(node) || isOption(node, byId)} />
              </span>
            </div>
            {node.kind === "n_of" && node.n != null && !pair && (
              <p className="req-choose" data-testid="choose-n">
                {chooseLine(node.n, options)}
              </p>
            )}
            {node.unsure && node.unsure_reason && (
              <p className="req-unclear" data-testid="unsure-reason">
                Why it is unclear: {node.unsure_reason.trim().replace(/([^.!?])$/, "$1.")} Check with your academic advisor.
              </p>
            )}
            {node.assigned.length > 0 && (
              <ul className={`req-courses${isCourseRow(node) ? " req-terms" : ""}`}>
                {node.assigned.map((course) => (
                  <li key={`${course.course_id}-${course.term}`} data-state={course.state}>
                    {/* A course row's label already names the course (cross-listings included):
                        show only the term, colored by state (green taken, amber in progress). */}
                    {isCourseRow(node)
                      ? formatTerm(course.term)
                      : `${course.state === "completed" ? "✓" : "◔"} ${course.code} · ${formatTerm(course.term)}`}
                  </li>
                ))}
              </ul>
            )}
            {/* A course row's missing line is its own code again, so it is left out. */}
            {node.missing.length > 0 && !isCourseRow(node) && (
              <ul className="req-missing">
                {node.missing.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            )}
          </li>
        );
  };

  return (
    <>
      {canCollapse && (
        <div className="tree-tools">
          <button type="button" className="btn small" onClick={() => setClosed(new Set())} data-testid="expand-all">
            Expand all
          </button>
          <button type="button" className="btn small" onClick={() => setClosed(new Set([...parents].filter((id) => { const n = byId.get(id); return !n || !isChoicePair(n, byId); })))} data-testid="collapse-all">
            Collapse all
          </button>
        </div>
      )}
    <ul className="req-tree" data-testid={testId}>
      {nodes.map((node) => {
        if (node.parent === null || !wide.has(node.parent)) return row(node);
        const kids = kidsOf.get(node.parent) ?? [];
        if (kids[0]?.id !== node.id) return null; // drawn with the first child
        const depth = depthById.get(node.id) ?? 0;
        return (
          <li
            key={`columns-${node.parent}`}
            className="req-columns-wrap"
            hidden={canCollapse && underClosed(node, byId, closed)}
            style={{ marginLeft: `${Math.min(depth, MAX_INDENT) * 20}px` }}
          >
            <ul className="req-columns" data-testid="req-columns">
              {kids.map((kid) => row(kid, true))}
            </ul>
          </li>
        );
      })}
    </ul>
    </>
  );
}
