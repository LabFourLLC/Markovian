"use client";

import { Bot, KeyRound, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useAuth } from "./auth-provider";

export function AuthScreen() {
  const { config, login, setup } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const setupRequired = config?.setup_required ?? false;
  const oidcError =
    typeof window !== "undefined"
      ? new URLSearchParams(window.location.search).get("auth_error")
      : null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      if (setupRequired) await setup(email, password, displayName);
      else await login(email, password);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Authentication failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-intro">
        <div className="auth-brand">
          <span className="brand-mark"><Bot size={22} /></span>
          <strong>Control Center</strong>
        </div>
        <div className="auth-intro-copy">
          <p className="eyebrow">Private agent workspace</p>
          <h1>Your work.<br />Your agents.<br />Your control.</h1>
          <p>
            Plan projects, delegate execution, and verify every result from one
            private control center.
          </p>
        </div>
        <div className="auth-assurance">
          <ShieldCheck size={17} />
          <span>Workspace-scoped access · Audited agent actions · Human approvals</span>
        </div>
      </section>

      <section className="auth-form-panel">
        <div className="auth-form-wrap">
          <p className="eyebrow">{setupRequired ? "First-time setup" : "Welcome back"}</p>
          <h2>{setupRequired ? "Create the owner account" : "Sign in to your workspace"}</h2>
          <p className="auth-subtitle">
            {setupRequired
              ? "This one-time step initializes the private workspace."
              : "Use your team account or single sign-on."}
          </p>

          {oidcError || error ? (
            <div className="auth-error">{error || oidcError}</div>
          ) : null}

          {config?.local_enabled ? (
            <form className="form" onSubmit={submit}>
              {setupRequired ? (
                <label>
                  Display name
                  <input
                    autoFocus
                    value={displayName}
                    onChange={(event) => setDisplayName(event.target.value)}
                    placeholder="Your name"
                    required
                  />
                </label>
              ) : null}
              <label>
                Email
                <input
                  autoFocus={!setupRequired}
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@company.com"
                  required
                />
              </label>
              <label>
                Password
                <input
                  type="password"
                  autoComplete={setupRequired ? "new-password" : "current-password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder={setupRequired ? "At least 12 characters" : "Your password"}
                  minLength={setupRequired ? 12 : 1}
                  required
                />
              </label>
              <button className="button primary auth-submit" disabled={pending}>
                <KeyRound size={16} />
                {pending
                  ? "Please wait…"
                  : setupRequired
                    ? "Create owner account"
                    : "Sign in"}
              </button>
            </form>
          ) : null}

          {config?.oidc_enabled && config.oidc_login_url ? (
            <>
              {config.local_enabled ? <div className="auth-divider">or</div> : null}
              <a className="button secondary auth-submit" href={`${config.oidc_login_url}?return_to=/`}>
                Continue with {config.oidc_display_name}
              </a>
            </>
          ) : null}

          {config && !config.local_enabled && !config.oidc_enabled ? (
            <div className="auth-error">No authentication method is enabled.</div>
          ) : null}
        </div>
      </section>
    </main>
  );
}
