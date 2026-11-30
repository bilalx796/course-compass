// Sign-out (docs/spec.md → Frontend structure → Signed-in state).

import { useState } from "react";
import { signOut } from "../api/auth";
import { endSession } from "../auth/session";
import { useNavigate } from "react-router-dom";

export function SignOutButton({ className = "btn" }: { className?: string }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  async function onClick() {
    setBusy(true);
    try {
      await signOut();
    } catch {
      // Ignored, a 401 from an already-expired session included: the session ends either way.
    }
    endSession();
    navigate("/signin", { replace: true }); // no remembered page
  }

  return (
    <button type="button" className={className} onClick={onClick} disabled={busy}>
      Sign out
    </button>
  );
}
