"use client";

import type { ReactNode } from "react";
import { useAuth } from "./auth-provider";
import { AuthScreen } from "./auth-screen";

export function AuthGate({ children }: { children: ReactNode }) {
  const { user, loading, error, refresh } = useAuth();
  if (loading) {
    return (
      <div className="auth-loading">
        <span className="brand-mark"><span className="spin">◌</span></span>
        <p>Loading your workspace…</p>
      </div>
    );
  }
  if (!user && error) {
    return (
      <div className="auth-loading">
        <span className="brand-mark">!</span>
        <div>
          <h2>Unable to reach your workspace</h2>
          <p>{error}</p>
        </div>
        <button className="button primary" onClick={() => void refresh()}>
          Try again
        </button>
      </div>
    );
  }
  if (!user) return <AuthScreen />;
  return children;
}
