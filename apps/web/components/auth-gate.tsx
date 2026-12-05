"use client";

import type { ReactNode } from "react";
import { useAuth } from "./auth-provider";
import { AuthScreen } from "./auth-screen";

export function AuthGate({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="auth-loading">
        <span className="brand-mark"><span className="spin">◌</span></span>
        <p>Loading your workspace…</p>
      </div>
    );
  }
  if (!user) return <AuthScreen />;
  return children;
}
