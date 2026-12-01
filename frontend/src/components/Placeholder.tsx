// A scaffold placeholder for a screen that a later MR builds.
// The text field is local state on purpose: the session checks use it to see whether the page was
// reset (docs/spec.md → Frontend structure → Dev server and mock mode).

import { useState } from "react";

export function Placeholder({ title, step }: { title: string; step: string }) {
  const [scratch, setScratch] = useState("");
  return (
    <main className="page">
      <h1>{title}</h1>
      <p className="muted">Placeholder. This screen is built in {step}.</p>
      <label className="field">
        <span>Scratch field (placeholder page state)</span>
        <input
          data-testid="scratch"
          value={scratch}
          onChange={(event) => setScratch(event.target.value)}
        />
      </label>
    </main>
  );
}
