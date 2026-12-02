// Import status labels (docs/spec.md → Step 7a).

import type { ImportRow } from "../../api/types";

export const STATUS_LABELS: Record<ImportRow["status"], string> = {
  queued: "Queued",
  running: "Running…",
  succeeded: "Succeeded",
  failed: "Failed",
};
