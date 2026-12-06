// Record endpoints (docs/spec.md → API → Record).

import { api } from "./api";
import type { ParseResult, RecordEntry, RecordEntryIn, RecordList } from "./types";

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

/** Finds course codes in pasted text; saves nothing (API → Paste courses). */
export function parseCourses(text: string): Promise<ParseResult> {
  return api<ParseResult>("/api/record/parse", { method: "POST", body: { text } });
}

/** 1–60 entries, saved all or nothing; a 422's `fields` are keyed "<index>.<field>". */
export function addEntries(entries: RecordEntryIn[]): Promise<{ entries: RecordEntry[] }> {
  return api<{ entries: RecordEntry[] }>("/api/record/batch", { method: "POST", body: { entries } });
}
