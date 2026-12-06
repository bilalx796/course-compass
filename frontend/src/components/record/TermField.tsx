// The term control: recent terms, newest first, then *Older term…* with a season and a year
// (docs/spec.md → Frontend structure → Step 2 → Record form → Term). Shared with Step 2b's rows.

import { useMemo } from "react";
import { formatTerm, recentTerms, SEASONS, type Season } from "../../lib/terms";
import { OLDER, type TermInput } from "./fields";

export function TermField({
  id,
  name,
  value,
  onChange,
  label = "Choose a term",
  ariaLabel = "Term",
}: {
  id?: string;
  name: string;
  value: TermInput;
  onChange: (next: TermInput) => void;
  /** The first, empty option's text. */
  label?: string;
  /** The select's accessible name when it has no `<label>` (no `id`). */
  ariaLabel?: string;
}) {
  const recent = useMemo(() => recentTerms(), []);
  const now = recent[0];
  const older = name === "term" ? "older" : `${name}-older`; // the record form keeps its old names
  return (
    <>
      <select
        id={id}
        name={name}
        aria-label={id ? undefined : ariaLabel}
        value={value.choice}
        onChange={(event) => onChange({ ...value, choice: event.target.value })}
      >
        <option value="">{label}</option>
        {recent.map((code) => (
          <option key={code} value={code}>
            {formatTerm(code)}
            {code === now ? " (current)" : ""}
          </option>
        ))}
        <option value={OLDER}>Older term…</option>
      </select>
      {value.choice === OLDER && (
        <div className="older-term">
          <select
            name={`${older}-season`}
            aria-label="Season"
            value={value.season}
            onChange={(event) => onChange({ ...value, season: event.target.value as Season })}
          >
            {SEASONS.map((season) => (
              <option key={season} value={season}>
                {season}
              </option>
            ))}
          </select>
          <input
            name={`${older}-year`}
            aria-label="Year"
            inputMode="numeric"
            placeholder="Year"
            value={value.year}
            onChange={(event) => onChange({ ...value, year: event.target.value })}
          />
        </div>
      )}
    </>
  );
}
