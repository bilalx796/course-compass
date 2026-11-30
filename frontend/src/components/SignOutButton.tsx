// Sign-out (docs/spec.md → Frontend structure → Signed-in state → Sign-out). The button goes
// away at once: signOut() ends the session before it asks the server.

import { signOut } from "../auth/signOut";

export function SignOutButton({ className = "btn" }: { className?: string }) {
  return (
    <button type="button" className={className} onClick={signOut}>
      Sign out
    </button>
  );
}
