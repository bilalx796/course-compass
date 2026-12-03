// Admin rule endpoints (docs/spec.md → API → Admin: rules; Frontend structure → Steps 7a, 7b).

import { api, type Download } from "./api";
import type {
  AdminProgram,
  BatchStarted,
  DraftIn,
  ImportIn,
  ImportRow,
  ImportStarted,
  VersionDetail,
  VersionSummary,
} from "./types";

export function listAdminPrograms(): Promise<AdminProgram[]> {
  return api<AdminProgram[]>("/api/admin/programs");
}

export function listVersions(filter: {
  kind?: "program" | "prereq";
  program_slug?: string;
  course_id?: string;
  status?: VersionSummary["status"];
}): Promise<VersionSummary[]> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filter)) if (value !== undefined) query.set(key, value);
  return api<VersionSummary[]>(`/api/admin/rule-versions?${query}`);
}

export function getVersion(id: number): Promise<VersionDetail> {
  return api<VersionDetail>(`/api/admin/rule-versions/${id}`);
}

export function createDraft(body: DraftIn): Promise<VersionSummary> {
  return api<VersionSummary>("/api/admin/rule-versions", { method: "POST", body });
}

export function startImport(body: ImportIn): Promise<ImportStarted> {
  return api<ImportStarted>("/api/admin/imports", { method: "POST", body });
}

export function getImport(id: number): Promise<ImportRow> {
  return api<ImportRow>(`/api/admin/imports/${id}`);
}

export function startPrereqBatch(programSlug: string): Promise<BatchStarted> {
  return api<BatchStarted>("/api/admin/imports/prereq-batch", {
    method: "POST",
    body: { program_slug: programSlug },
  });
}

export function listBatch(batchId: string): Promise<ImportRow[]> {
  return api<ImportRow[]>(`/api/admin/imports?${new URLSearchParams({ batch_id: batchId })}`);
}

/** Saves a draft's document; the source text is sent unchanged (Step 7b → Buttons). */
export function saveDraft(id: number, document: unknown, sourceText: string): Promise<VersionSummary> {
  return api<VersionSummary>(`/api/admin/rule-versions/${id}`, {
    method: "PUT",
    body: { document, source_text: sourceText },
  });
}

export function approveVersion(id: number, acknowledgedWarnings: string[]): Promise<VersionSummary> {
  return api<VersionSummary>(`/api/admin/rule-versions/${id}/approve`, {
    method: "POST",
    body: { acknowledged_warnings: acknowledgedWarnings },
  });
}

export function discardVersion(id: number): Promise<VersionSummary> {
  return api<VersionSummary>(`/api/admin/rule-versions/${id}/discard`, { method: "POST" });
}

/** The seed file, as sent, with its Content-Disposition name. */
export function exportVersion(id: number): Promise<Download> {
  return api<Download>(`/api/admin/rule-versions/${id}/export`, { download: true });
}
