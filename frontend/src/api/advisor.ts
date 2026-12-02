// Advisor endpoint (docs/spec.md → API → Endpoints; Frontend structure → Step 4).

import { api } from "./api";
import type { AdvisorAnswer } from "./types";

/** A fallback above the advisor's 60 s deadline (Nginx may answer 504 at 75 s first). */
export const ASK_TIMEOUT_MS = 80_000;

/** The advisor's question limit after trimming (AI pipeline → Advisor flow). */
export const MAX_QUESTION = 1000;

export function ask(question: string): Promise<AdvisorAnswer> {
  return api<AdvisorAnswer>("/api/advisor/ask", {
    method: "POST",
    body: { question },
    timeoutMs: ASK_TIMEOUT_MS,
  });
}
