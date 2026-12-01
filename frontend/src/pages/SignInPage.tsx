// Screen 1, minimal for the scaffold: username and password → POST /api/auth/signin.
// The full screen (sign-up, demo accounts) is build-order step 2.

import { useState, type FormEvent } from "react";
import { Navigate, useLocation, type Location } from "react-router-dom";
import { signIn } from "../api/auth";
import { BAD_RESPONSE_MESSAGE, isApiError } from "../api/errors";
import type { Me } from "../api/types";
import { canSee, homeFor } from "../auth/session";
import { retrySignOut, signInWith } from "../auth/signOut";
import { useMe, useSignOutState, useSigningIn } from "../auth/useMe";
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
  const signOut = useSignOutState();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const signingIn = useSigningIn();

  // The one navigation after sign-in: startSession() sets ["me"] and remounts this page, which
  // then goes to the remembered page. Opening /signin while signed in (no remembered page) goes
  // to the home page.
  if (me.isPending) return <Loading />;
  if (me.data) return <Navigate to={targetFor(me.data, location.state)} replace />;

  // Sign-in and sign-out are never in flight together; signInWith and retrySignOut enforce it,
  // the disabled buttons only show it.
  const signingOut = signOut.status === "pending";

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await signInWith(() => signIn({ username, password }));
    } catch (caught) {
      setError(isApiError(caught) && caught.message ? caught.message : BAD_RESPONSE_MESSAGE);
    }
  }

  return (
    <main className="signin">
      <form className="card signin-card" onSubmit={onSubmit}>
        <h1>Sign in to Course Compass</h1>
        {signOut.status === "failed" && (
          <div className="form-error" role="alert" data-testid="signout-failed">
            <p>Sign-out didn't finish: {signOut.message}</p>
            <button type="button" className="btn" onClick={retrySignOut} disabled={signingIn}>
              Retry sign-out
            </button>
          </div>
        )}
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
        <button type="submit" className="btn primary" disabled={signingIn || signingOut}>
          {signingOut ? "Signing out…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
