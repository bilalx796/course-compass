// Screen 1, minimal for the scaffold: username and password → POST /api/auth/signin.
// The full screen (sign-up, demo accounts) is build-order step 2.

import { useState, type FormEvent } from "react";
import { Navigate, useLocation, type Location } from "react-router-dom";
import { signIn } from "../api/auth";
import { BAD_RESPONSE_MESSAGE, isApiError } from "../api/errors";
import type { Me } from "../api/types";
import { canSee, homeFor, startSession } from "../auth/session";
import { useMe } from "../auth/useMe";
import { Loading } from "../components/PageState";

/** The remembered page (search and hash included) if the role may see it, else the home page. */
function targetFor(me: Me, state: unknown): string {
  const from = (state as { from?: Location } | null)?.from;
  if (from && canSee(me.role, from.pathname)) return from.pathname + from.search + from.hash;
  return homeFor(me.role);
}

export function SignInPage() {
  const location = useLocation();
  const me = useMe();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // The one navigation after sign-in: startSession() sets ["me"] and remounts this page, which
  // then goes to the remembered page. Opening /signin while signed in (no remembered page) goes
  // to the home page.
  if (me.isPending) return <Loading />;
  if (me.data) return <Navigate to={targetFor(me.data, location.state)} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      // Outside the session: an old session's 401 or cancellation can't cancel this.
      startSession(await signIn({ username, password }));
    } catch (caught) {
      setError(isApiError(caught) && caught.message ? caught.message : BAD_RESPONSE_MESSAGE);
      setBusy(false);
    }
  }

  return (
    <main className="signin">
      <form className="card signin-card" onSubmit={onSubmit}>
        <h1>Sign in to Course Compass</h1>
        <label className="field">
          <span>Username</span>
          <input
            name="username"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            required
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn primary" disabled={busy}>
          Sign in
        </button>
      </form>
    </main>
  );
}
