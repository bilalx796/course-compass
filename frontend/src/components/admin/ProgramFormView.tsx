// The program form (docs/spec.md → Step 7a → Program form): the document's `program` block plus
// the Guide text. The API checks the fields; a 422 shows its message and the form keeps its input.

import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { getProgramNames } from "../../api/auth";
import type { ProgramForm } from "../../api/types";
import { PROGRAM_NAMES_KEY } from "../record/queries";

export const MAX_TEXT = 40_000;

export function ProgramFormView({
  initial,
  slugLocked,
  submitLabel,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  initial: ProgramForm;
  slugLocked: boolean;
  submitLabel: string;
  pending: boolean;
  error: string | null;
  onSubmit: (form: ProgramForm, text: string) => void;
  onCancel: () => void;
}) {
  const names = useQuery({ queryKey: PROGRAM_NAMES_KEY, queryFn: getProgramNames, staleTime: Infinity });
  const [form, setForm] = useState<ProgramForm>(initial);
  const [text, setText] = useState("");
  const length = text.trim().length;
  const set = (field: keyof ProgramForm) => (value: string) => setForm((f) => ({ ...f, [field]: value }));

  function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || length === 0 || length > MAX_TEXT) return;
    onSubmit(form, text);
  }

  const field = (key: keyof ProgramForm, label: string, extra: { disabled?: boolean } = {}) => (
    <label className="field">
      <span>{label}</span>
      <input name={key} value={form[key]} disabled={extra.disabled} onChange={(e) => set(key)(e.target.value)} />
    </label>
  );

  return (
    <form className="admin-form" onSubmit={submit} data-testid="program-form" noValidate>
      <div className="admin-form-grid">
        {field("slug", "Slug", { disabled: slugLocked })}
        {field("name", "Name")}
        <label className="field">
          <span>Declared name</span>
          <select name="declared_name" value={form.declared_name} onChange={(e) => set("declared_name")(e.target.value)}>
            <option value="">Choose…</option>
            {names.data?.map((n) => (
              <option key={n.name} value={n.name}>
                {n.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Type</span>
          <select name="type" value={form.type} onChange={(e) => set("type")(e.target.value)}>
            <option value="major">major</option>
            <option value="certificate">certificate</option>
          </select>
        </label>
        {field("catalog_year", "Catalog year")}
        {field("source_url", "Guide URL")}
        {field("scope_note", "Scope note")}
      </div>
      <label className="field">
        <span>Guide text</span>
        <textarea name="source_text" rows={8} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <p className={length > MAX_TEXT ? "form-error" : "muted small"} data-testid="text-counter">
        {length.toLocaleString("en-US")} / {MAX_TEXT.toLocaleString("en-US")} characters
      </p>
      {error && (
        <p className="form-error" role="alert" data-testid="form-error">
          {error}
        </p>
      )}
      <div className="add-actions">
        <button type="submit" className="btn primary" disabled={pending || length === 0 || length > MAX_TEXT}>
          {submitLabel}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
