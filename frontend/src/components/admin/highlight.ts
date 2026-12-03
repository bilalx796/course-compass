// The review page's source text, cut into segments at every flag and quote boundary
// (docs/spec.md → Frontend structure → Step 7b → Layout 4). Offsets come from the API's
// `highlights`, into its normalized `source`; nothing is re-normalized here.

import type { Highlights } from "../../api/types";

export const FLAG_NOTE = "Instruction-like text: treated as data.";

export interface Segment {
  text: string;
  /** Ids of the items whose quote covers this segment. */
  quotedBy: string[];
  /** Ids whose quote starts here: their label goes before this segment. */
  labels: string[];
  flagged: boolean;
  /** A flag ends here: its note goes after this segment. */
  flagEnds: boolean;
}

export function segments({ source, flags, quotes }: Highlights): Segment[] {
  const clamp = (n: number) => Math.max(0, Math.min(source.length, n));
  const spans = [...flags, ...quotes].map((s) => ({ ...s, start: clamp(s.start), end: clamp(s.end) }));
  const cuts = [...new Set([0, source.length, ...spans.flatMap((s) => [s.start, s.end])])].sort((a, b) => a - b);
  const out: Segment[] = [];
  for (let i = 0; i + 1 < cuts.length; i++) {
    const [from, to] = [cuts[i], cuts[i + 1]];
    if (from === to) continue;
    const quoting = quotes.filter((q) => clamp(q.start) <= from && clamp(q.end) >= to);
    out.push({
      text: source.slice(from, to),
      quotedBy: [...new Set(quoting.map((q) => q.id))],
      labels: [...new Set(quotes.filter((q) => clamp(q.start) === from && clamp(q.end) > from).map((q) => q.id))],
      flagged: flags.some((f) => clamp(f.start) <= from && clamp(f.end) >= to),
      flagEnds: flags.some((f) => clamp(f.end) === to && clamp(f.start) < to),
    });
  }
  return out;
}
