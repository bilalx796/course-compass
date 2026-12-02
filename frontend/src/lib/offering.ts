// The typically-offered hint (docs/spec.md → Course data import → Planner). A hint only, never a
// rule: it never blocks anything. Shown in the planner's search results (Step 5).

import { parseTerm, type Season } from "./terms";

const SEASONS: Season[] = ["Fall", "Spring", "Summer"];

export interface OfferingHint {
  text: string;
  /** "<code> is not typically offered in <season>.", or null. */
  warning: string | null;
}

/** null when `typically_offered` is null: nothing is shown and nothing is warned. */
export function offeringHint(typicallyOffered: string | null, term: string, code: string): OfferingHint | null {
  if (typicallyOffered === null) return null;
  const seasons = typicallyOffered
    .split(",")
    .map((token) => token.trim().toLowerCase())
    .map((token) => SEASONS.find((season) => season.toLowerCase() === token))
    .filter((season): season is Season => season !== undefined);
  if (seasons.length === 0) {
    return { text: typicallyOffered.trim() === "" ? "No offering data" : typicallyOffered, warning: null };
  }
  const text = `Typically offered: ${seasons.join(", ")} (per Course Search & Enroll — not a guarantee).`;
  const planned = parseTerm(term)?.season;
  const warning = planned && !seasons.includes(planned) ? `${code} is not typically offered in ${planned}.` : null;
  return { text, warning };
}
