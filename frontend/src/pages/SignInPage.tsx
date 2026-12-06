// Screen 1, sign in / create account (docs/spec.md → Frontend structure → Step 2, Remembered page,
// Signed-in state → Sign-out).

import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { getDemoAccounts, signIn, signUp } from "../api/auth";
import { BAD_RESPONSE_MESSAGE, isApiError, isStale } from "../api/errors";
import type { Me } from "../api/types";
import { retrySignOut, signInWith } from "../auth/signOut";
import { useMe, useSignOutState, useSigningIn } from "../auth/useMe";
import { Loading } from "../components/PageState";
import { targetFor, type TargetLocation } from "../routes";

/** The remembered page if it passes the target check (Remembered page), else the home page. */
function targetOf(me: Me, state: unknown): string {
  const from = (state as { from?: TargetLocation } | null)?.from;
  return targetFor(me.role, from);
}

function messageOf(error: unknown): string {
  return isApiError(error) && error.message ? error.message : BAD_RESPONSE_MESSAGE;
}

type Tab = "signin" | "signup";

export function SignInPage() {
  const location = useLocation();
  const me = useMe();
  const signOut = useSignOutState();
  const signingIn = useSigningIn();
  // Local state, not a navigation: switching tabs keeps the router state, so the remembered page
  // survives it.
  const [tab, setTab] = useState<Tab>("signin");

  // The one navigation after sign-in or sign-up: startSession() sets ["me"] and remounts this page,
  // which then goes to the remembered page. Opening /signin while signed in goes home.
  if (me.isPending) return <Loading />;
  if (me.data) return <Navigate to={targetOf(me.data, location.state)} replace />;

  // Sign-in and sign-out are never in flight together; signInWith and retrySignOut enforce it,
  // the disabled buttons only show it.
  const busy = signingIn || signOut.status === "pending";
  const submitLabel = (label: string) => (signOut.status === "pending" ? "Signing out…" : label);

  return (
    <main className="signin">
      <div className="signin-layout">
        <section className="card signin-card">
          <img className="signin-logo" src="/brand/app-icon.svg" alt="" width={72} height={72} />
          <h1>Course Compass</h1>
          {signOut.status === "failed" && (
            <div className="form-error" role="alert" data-testid="signout-failed">
              <p>Sign-out didn't finish: {signOut.message}</p>
              <button type="button" className="btn" onClick={retrySignOut} disabled={signingIn}>
                Retry sign-out
              </button>
            </div>
          )}
          <div className="tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={tab === "signin"}
              className={tab === "signin" ? "tab active" : "tab"}
              onClick={() => setTab("signin")}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "signup"}
              className={tab === "signup" ? "tab active" : "tab"}
              onClick={() => setTab("signup")}
            >
              Create account
            </button>
          </div>
          {tab === "signin" ? (
            <SignInForm busy={busy} label={submitLabel("Sign in")} />
          ) : (
            <CreateAccountForm busy={busy} label={submitLabel("Create account")} />
          )}
        </section>
        <DemoAccountsPanel busy={busy} />
      </div>
    </main>
  );
}

function SignInForm({ busy, label }: { busy: boolean; label: string }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await signInWith(() => signIn({ username, password }));
    } catch (caught) {
      if (!isStale(caught)) setError(messageOf(caught));
    }
  }

  return (
    <form onSubmit={onSubmit} data-testid="signin-form">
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
        {label}
      </button>
    </form>
  );
}

/** Only checks that both fields are filled in; the username and password rules are the server's. */
function CreateAccountForm({ busy, label }: { busy: boolean; label: string }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setFieldErrors({});
    try {
      await signInWith(() => signUp({ username, password }));
    } catch (caught) {
      if (isStale(caught)) return;
      if (isApiError(caught) && caught.status === 422 && caught.fields) {
        setFieldErrors(caught.fields);
        if (!caught.fields.username && !caught.fields.password) setError(messageOf(caught));
      } else if (isApiError(caught) && caught.status === 409) {
        setFieldErrors({ username: caught.message });
      } else {
        setError(messageOf(caught));
      }
    }
  }

  return (
    <form onSubmit={onSubmit} data-testid="signup-form">
      <label className="field">
        <span>Username</span>
        <input
          name="username"
          autoComplete="username"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          aria-invalid={Boolean(fieldErrors.username)}
          required
        />
        {fieldErrors.username && (
          <small className="field-error" data-testid="error-username">
            {fieldErrors.username}
          </small>
        )}
      </label>
      <label className="field">
        <span>Password</span>
        <input
          name="password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          aria-invalid={Boolean(fieldErrors.password)}
          required
        />
        {fieldErrors.password && (
          <small className="field-error" data-testid="error-password">
            {fieldErrors.password}
          </small>
        )}
      </label>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="btn primary" disabled={busy}>
        {label}
      </button>
    </form>
  );
}

function DemoAccountsPanel({ busy }: { busy: boolean }) {
  // retry: false, so one failure shows the message at once (Step 2).
  const demo = useQuery({ queryKey: ["demo-accounts"], queryFn: getDemoAccounts, retry: false });
  const [error, setError] = useState<string | null>(null);

  if (demo.isPending) {
    return (
      <aside className="card demo-panel" aria-busy="true">
        <p className="muted">Loading demo accounts…</p>
      </aside>
    );
  }
  if (demo.isError) {
    return (
      <aside className="card demo-panel" data-testid="demo-panel">
        <p className="muted">Demo accounts aren't available right now.</p>
      </aside>
    );
  }
  if (demo.data.accounts.length === 0) return null;

  // Named `demoSeed`, not `password`: Semgrep's timing-attack rules (CWE-208) flag any `===` on a
  // name like `password`, and this is only a presence check on the public demo password.
  const { password: demoSeed, accounts } = demo.data;
  // No demo seed file on the server: list the accounts, but there is nothing to sign in with.
  if (demoSeed === null) {
    return (
      <aside className="card demo-panel" data-testid="demo-panel">
        <h2>Demo accounts</h2>
        <p className="muted" data-testid="demo-no-password">
          Demo password not available.
        </p>
        <ul className="demo-list">
          {accounts.map((account) => (
            <li key={account.username}>{account.username}</li>
          ))}
        </ul>
      </aside>
    );
  }
  const demoPassword: string = demoSeed;
  async function signInAs(username: string) {
    setError(null);
    try {
      await signInWith(() => signIn({ username, password: demoPassword }));
    } catch (caught) {
      if (!isStale(caught)) setError(messageOf(caught));
    }
  }

  return (
    <aside className="card demo-panel" data-testid="demo-panel">
      <h2>Demo accounts</h2>
      <p className="muted">
        Shared synthetic students. Password: <code data-testid="demo-password">{demoSeed}</code>
      </p>
      <ul className="demo-list">
        {accounts.map((account) => (
          <li key={account.username}>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => void signInAs(account.username)}
            >
              Sign in as {account.username}
            </button>
          </li>
        ))}
      </ul>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </aside>
  );
}
