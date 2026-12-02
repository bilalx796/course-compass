// Admin queries (docs/spec.md → Frontend structure → Step 7a → Data).

import { useQuery } from "@tanstack/react-query";
import { getImport, getVersion, listAdminPrograms, listBatch, listVersions } from "../../api/admin";
import type { ImportRow } from "../../api/types";

export const ADMIN_PROGRAMS_KEY = ["admin", "programs"] as const;
const POLL_MS = 2000;

const busy = (row: ImportRow) => row.status === "queued" || row.status === "running";

export function useAdminPrograms() {
  return useQuery({ queryKey: ADMIN_PROGRAMS_KEY, queryFn: listAdminPrograms });
}

export function publishedKey(slug: string) {
  return ["admin", "published", slug] as const;
}

/** The published version's id: the programs list gives only its number. Null if none. */
export async function fetchPublishedId(slug: string): Promise<number | null> {
  const rows = await listVersions({ kind: "program", program_slug: slug, status: "published" });
  return rows[0]?.id ?? null;
}

export function versionKey(id: number) {
  return ["admin", "version", id] as const;
}

export function useVersion(id: number | null) {
  return useQuery({
    queryKey: versionKey(id ?? 0),
    queryFn: () => getVersion(id as number),
    enabled: id !== null,
  });
}

/** Refetched every 2 s while queued or running. */
export function useImport(id: number) {
  return useQuery({
    queryKey: ["admin", "import", id],
    queryFn: () => getImport(id),
    refetchInterval: (query) => (query.state.data && !busy(query.state.data) ? false : POLL_MS),
  });
}

/** Refetched every 2 s while any import in the batch is queued or running. */
export function useBatch(batchId: string | null) {
  return useQuery({
    queryKey: ["admin", "batch", batchId],
    queryFn: () => listBatch(batchId as string),
    enabled: batchId !== null,
    refetchInterval: (query) => (query.state.data && !query.state.data.some(busy) ? false : POLL_MS),
  });
}
