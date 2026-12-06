// Program and audit endpoints (docs/spec.md → API → Endpoints). A slug goes into a path as one
// segment, encoded, like a course_id (Frontend structure → Step 2).

import { api } from "./api";
import type { Discovery, DiscoveryView, ProgramAudit, ProgramSummary } from "./types";

export function getPrograms(): Promise<ProgramSummary[]> {
  return api<ProgramSummary[]>("/api/programs");
}

export function getAudit(slug: string): Promise<ProgramAudit> {
  return api<ProgramAudit>(`/api/audit/${encodeURIComponent(slug)}`);
}

/** The close view sends no `view`; the related view sends `?view=related` (Step 6). */
export function getDiscovery(view: DiscoveryView = "close"): Promise<Discovery> {
  return api<Discovery>(view === "related" ? "/api/discovery?view=related" : "/api/discovery");
}
