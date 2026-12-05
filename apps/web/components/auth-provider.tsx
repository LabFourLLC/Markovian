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

  const refresh = useCallback(async () => {
    try {
      setUser(await getMe());
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) setUser(null);
      else setUser(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const authConfig = await getAuthConfig();
        if (!active) return;
        setConfig(authConfig);
        await refresh();
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [refresh]);

  async function login(email: string, password: string) {
    const authenticated = await loginRequest(email, password);
    setUser(authenticated);
    setConfig(await getAuthConfig());
  }

  async function setup(email: string, password: string, displayName: string) {
    const authenticated = await setupOwner({
      email,
      password,
      display_name: displayName,
    });
    setUser(authenticated);
    setConfig(await getAuthConfig());
  }

  async function logout() {
    await logoutRequest();
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ config, user, loading, login, setup, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}
