// The requirement rows (docs/spec.md → Frontend structure → Step 3b → Requirements). The list is
// in the engine's depth-first tree order already; each row is indented by its depth, counted
// through `parent`. Everything shown is the node as sent.

import { useState, type ReactNode } from "react";
import type { NodeResult } from "../../api/types";
import { formatTerm } from "../../lib/terms";
import { ChevronIcon } from "../Icons";
import { StatusBadge } from "./StatusBadge";

/** The indent stops growing after this depth. */
const MAX_INDENT = 3;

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
  const canCollapse = collapsible && parents.size > 0;
  const toggle = (id: string) =>
    setClosed((before) => {
      const after = new Set(before);
      if (after.has(id)) after.delete(id);
      else after.add(id);
      return after;
    });
  return (
    <>
      {canCollapse && (
        <div className="tree-tools">
          <button type="button" className="btn small" onClick={() => setClosed(new Set())} data-testid="expand-all">
            Expand all
          </button>
          <button type="button" className="btn small" onClick={() => setClosed(new Set(parents))} data-testid="collapse-all">
            Collapse all
          </button>
        </div>
      )}
    <ul className="req-tree" data-testid={testId}>
      {nodes.map((node) => {
        const depth = depthById.get(node.id) ?? 0;
        const hasChildren = canCollapse && parents.has(node.id);
        const open = !closed.has(node.id);
        return (
          <li
            key={node.id}
            className={`req-row${node.parent === null ? " req-top" : ""}${depth > 0 ? " req-nested" : ""}`}
            data-node-id={node.id}
            data-depth={depth}
            hidden={canCollapse && underClosed(node, byId, closed)}
            style={{ marginLeft: `${Math.min(depth, MAX_INDENT) * 20}px` }}
          >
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
              <span className="req-label">{node.label}</span>
              {node.unsure && <span className="tag" data-testid="rule-unclear">rule unclear</span>}
              <span className="req-end">
                {action?.(node)}
                <StatusBadge status={node.status} />
              </span>
            </div>
            {node.assigned.length > 0 && (
              <ul className="req-courses">
                {node.assigned.map((course) => (
                  <li key={`${course.course_id}-${course.term}`} data-state={course.state}>
                    {course.state === "completed" ? "✓" : "◔"} {course.code} · {formatTerm(course.term)}
                  </li>
                ))}
              </ul>
            )}
            {node.missing.length > 0 && (
              <ul className="req-missing">
                {node.missing.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ul>
    </>
  );
}
