"use client";

import React, {
  createContext, useContext, useState, useEffect, useCallback, ReactNode,
} from "react";
import { initSuperTokens } from "@/lib/supertokens";
import { fetchUserProfile, authSignOut, authSessionExists } from "@/lib/api/auth";

// ─── Types ────────────────────────────────────────────────────────────────────

export interface AuthUser {
  user_id:  string;
  name:     string;
  email:    string;
  org_id:   string;
  org_name: string;
}

interface AuthCtx {
  user:    AuthUser | null;
  loading: boolean;
  refresh: () => Promise<void>;
  logout:  () => Promise<void>;
}

// ─── Context ──────────────────────────────────────────────────────────────────

const Ctx = createContext<AuthCtx>({
  user: null, loading: true,
  refresh: async () => {}, logout: async () => {},
});

// Initialise SuperTokens once (safe to call multiple times — idempotent)
initSuperTokens();

export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [user,    setUser]    = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const sessionExists = await authSessionExists();
      if (!sessionExists) {
        setUser(null);
        return;
      }
      const profile = await fetchUserProfile();
      setUser(profile);
    } catch {
      setUser(null);
    }
  }, []);

  // Rehydrate session on mount
  useEffect(() => {
    refresh().finally(() => setLoading(false));
  }, [refresh]);

  const logout = useCallback(async () => {
    setUser(null);
    try {
      localStorage.removeItem("da_active_db");
      localStorage.removeItem("da_org_id");
    } catch { /* ignore */ }
    try {
      await authSignOut();
    } catch { /* ignore */ }
  }, []);

  return (
    <Ctx.Provider value={{ user, loading, refresh, logout }}>
      {children}
    </Ctx.Provider>
  );
};

export const useAuth = () => useContext(Ctx);
