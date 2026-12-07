"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  ApiError,
  getAuthConfig,
  getMe,
  login as loginRequest,
  logout as logoutRequest,
  setupOwner,
  type AuthConfig,
  type AuthUser,
} from "@/lib/api";

type AuthContextValue = {
  config: AuthConfig | null;
  user: AuthUser | null;
  loading: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  setup: (email: string, password: string, displayName: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const current = await getMe();
      setUser(current);
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        setUser(null);
        setError(null);
      } else {
        // A rate limit or transient server/network failure must not look like
        // a logout. Keep the last known user and let the shell offer a retry.
        setError(
          caught instanceof Error ? caught.message : "Unable to reach the server",
        );
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const authConfig = await getAuthConfig();
        if (!active) return;
        setConfig(authConfig);
      } catch (caught) {
        if (!active) return;
        setError(
          caught instanceof Error ? caught.message : "Unable to load authentication",
        );
      }
      await refresh();
      if (active) setLoading(false);
    })();
    return () => {
      active = false;
    };
  }, [refresh]);

  async function login(email: string, password: string) {
    const authenticated = await loginRequest(email, password);
    setUser(authenticated);
    setError(null);
    setConfig(await getAuthConfig());
  }

  async function setup(email: string, password: string, displayName: string) {
    const authenticated = await setupOwner({
      email,
      password,
      display_name: displayName,
    });
    setUser(authenticated);
    setError(null);
    setConfig(await getAuthConfig());
  }

  async function logout() {
    await logoutRequest();
    setUser(null);
    setError(null);
  }

  return (
    <AuthContext.Provider
      value={{ config, user, loading, error, login, setup, logout, refresh }}
    >
      {children}
    </AuthContext.Provider>
  );
}
