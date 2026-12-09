// Declared programs on the record screen (docs/spec.md → Frontend structure → Step 2).
// A program-names failure stays inside this panel; the rest of the page keeps working.

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { getProgramNames } from "../../api/auth";
import { isApiError, isHandledElsewhere } from "../../api/errors";
import type { Me } from "../../api/types";
import { messageOf, PROGRAM_NAMES_KEY } from "./queries";
import { saveDeclaredProgramsOptions, startOfSave } from "./saveDeclaredPrograms";

const MAX_PROGRAMS = 3;

export function DeclaredPrograms({ me }: { me: Me }) {
  const names = useQuery({
    queryKey: PROGRAM_NAMES_KEY,
    queryFn: getProgramNames,
    staleTime: Infinity, // not refetched within a session
  });
  const [selected, setSelected] = useState<string[]>(me.declared_programs);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const save = useMutation({
    ...saveDeclaredProgramsOptions((outcome) => setSaved(outcome === "saved")),
    onError: (caught: unknown) => {
      if (isHandledElsewhere(caught)) return; // stale, or user_mismatch (the account notice)
      setError(
        isApiError(caught) && caught.fields?.names ? caught.fields.names : messageOf(caught),
      );
    },
  });

  // Ticking a box changes nothing until *Save programs*; say so, or leaving looks like a reset.
  const unsaved =
    selected.length !== me.declared_programs.length ||
    selected.some((name) => !me.declared_programs.includes(name));

  function toggle(name: string, on: boolean) {
    setSaved(false);
    setSelected((current) => (on ? [...current, name] : current.filter((n) => n !== name)));
  }

  return (
    <section className="card declared" data-testid="declared-programs">
      <h2>Declared programs</h2>
      {names.isPending && <p className="muted">Loading…</p>}
      {names.isError && !isHandledElsewhere(names.error) && (
        <div role="alert" data-testid="program-names-error">
          <p className="form-error">{messageOf(names.error)}</p>
          <button type="button" className="btn" onClick={() => void names.refetch()}>
            Retry
          </button>
        </div>
      )}
      {names.data && (
        <>
          <p className="muted">
            Up to {MAX_PROGRAMS}. Programs in <b>bold</b> can be audited in the app; the others are
            saved but not audited yet.
          </p>
          <ul className="program-list">
            {names.data.map(({ name, slug }) => {
              const checked = selected.includes(name);
              return (
                <li key={name}>
                  <label className="inline">
                    <input
                      type="checkbox"
                      name="program"
                      value={name}
                      checked={checked}
                      disabled={!checked && selected.length >= MAX_PROGRAMS}
                      onChange={(event) => toggle(name, event.target.checked)}
                    />
                    {/* A slug means published rules: the engine can audit this program. */}
                    {slug ? <b data-testid="program-supported">{name}</b> : name}
                  </label>
                </li>
              );
            })}
          </ul>
          {error && <p className="form-error" role="alert">{error}</p>}
          {saved && !unsaved && <p className="muted" data-testid="programs-saved">Saved.</p>}
          {unsaved && !save.isPending && (
            <p className="unsaved-note" role="status" data-testid="programs-unsaved">
              Not saved yet. Press Save programs to keep these changes.
            </p>
          )}
          <button
            type="button"
            className="btn primary"
            disabled={save.isPending}
            onClick={() => {
              setError(null);
              setSaved(false);
              save.mutate({ names: selected, start: startOfSave() });
            }}
          >
            Save programs
          </button>
        </>
      )}
    </section>
  );
}
