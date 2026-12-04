// The requirement rows (docs/spec.md → Frontend structure → Step 3b → Requirements). The list is
// in the engine's depth-first tree order already; each row is indented by its depth, counted
// through `parent`. Everything shown is the node as sent.

import type { ReactNode } from "react";
import type { NodeResult } from "../../api/types";
import { formatTerm } from "../../lib/terms";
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

export function RequirementTree({
  nodes,
  action,
  testId,
}: {
  nodes: NodeResult[];
  /** Extra controls for a row, placed just left of its badge (the audit's *Ask the advisor*). */
  action?: (node: NodeResult) => ReactNode;
  testId: string;
}) {
  const depthById = depths(nodes);
  return (
    <ul className="req-tree" data-testid={testId}>
      {nodes.map((node) => {
        const depth = depthById.get(node.id) ?? 0;
        return (
          <li
            key={node.id}
            className={`req-row${node.parent === null ? " req-top" : ""}`}
            data-node-id={node.id}
            data-depth={depth}
            style={{ marginLeft: `${Math.min(depth, MAX_INDENT) * 20}px` }}
          >
            <div className="req-head">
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
  );
}
