// Record endpoints (docs/spec.md → API → Record).

import { api } from "./api";
import type { RecordEntry, RecordEntryIn, RecordList } from "./types";

export function getRecord(): Promise<RecordList> {
  return api<RecordList>("/api/record");
}

export function addEntry(entry: RecordEntryIn): Promise<RecordEntry> {
  return api<RecordEntry>("/api/record", { method: "POST", body: entry });
}

/** Always all six fields, so the merged row is exactly what the form shows. */
export function editEntry(id: number, entry: RecordEntryIn): Promise<RecordEntry> {
  return api<RecordEntry>(`/api/record/${id}`, { method: "PATCH", body: entry });
}

export function deleteEntry(id: number): Promise<void> {
  return api<void>(`/api/record/${id}`, { method: "DELETE" });
}
