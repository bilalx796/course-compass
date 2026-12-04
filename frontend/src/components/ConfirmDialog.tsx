// The confirmation dialog for deleting, discarding and leaving with unsaved edits (docs/spec.md →
// Frontend structure → Restyle → Confirmation dialog). A native <dialog> opened with showModal():
// the browser dims the page, keeps Tab inside, and turns Esc into a cancel event.

import { useEffect, useRef } from "react";

export function ConfirmDialog({
  open,
  title,
  text,
  confirmLabel,
  pendingLabel,
  pending = false,
  error = null,
  onConfirm,
  onCancel,
  testId,
}: {
  open: boolean;
  title: string;
  text: string;
  confirmLabel: string;
  /** Shown on the confirm button while its request runs (*Deleting…*, *Discarding…*). */
  pendingLabel?: string;
  pending?: boolean;
  /** The request's error, shown inside the dialog; it stays open. */
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
  testId?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      dialog.showModal();
      cancelRef.current?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  // Focus goes back to the button that opened the dialog, if it is still on the page.
  useEffect(() => {
    if (open) return;
    const element = opener.current;
    opener.current = null;
    if (element instanceof HTMLElement && element.isConnected) element.focus();
  }, [open]);

  // Closing on unmount (for example a deleted row) keeps the page from staying inert.
  useEffect(() => () => ref.current?.close(), []);

  return (
    <dialog
      ref={ref}
      className="confirm-dialog"
      aria-labelledby={testId ? `${testId}-title` : undefined}
      data-testid={testId}
      onCancel={(event) => {
        // Esc: the same as Cancel, except while the request runs.
        event.preventDefault();
        if (!pending) onCancel();
      }}
    >
      <h2 id={testId ? `${testId}-title` : undefined}>{title}</h2>
      <p>{text}</p>
      {error && (
        <p className="form-error" role="alert" data-testid="dialog-error">
          {error}
        </p>
      )}
      <div className="dialog-buttons">
        <button type="button" className="btn danger" disabled={pending} onClick={onConfirm} data-testid="dialog-confirm">
          {pending && pendingLabel ? pendingLabel : confirmLabel}
        </button>
        <button
          ref={cancelRef}
          type="button"
          className="btn primary"
          disabled={pending}
          onClick={onCancel}
          data-testid="dialog-cancel"
        >
          Cancel
        </button>
      </div>
    </dialog>
  );
}
