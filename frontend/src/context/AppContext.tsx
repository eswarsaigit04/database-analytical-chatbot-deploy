"use client";

import React, { createContext, useContext, useState, useEffect, useMemo, ReactNode } from "react";
import type { DatabaseRecord } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

const STORAGE_KEY = "da_active_db";

interface AppCtx {
  orgId:      string;
  activeDb:   DatabaseRecord | null;
  setActiveDb:(db: DatabaseRecord | null) => void;
}

const Ctx = createContext<AppCtx>({
  orgId: "",
  activeDb: null, setActiveDb: () => {},
});

export const AppProvider = ({ children }: { children: ReactNode }) => {
  const { user } = useAuth();
  const [activeDb, setActiveDbState] = useState<DatabaseRecord | null>(null);

  // Rehydrate active DB from localStorage on mount
  useEffect(() => {
    try {
      const db = localStorage.getItem(STORAGE_KEY);
      if (db) setActiveDbState(JSON.parse(db));
    } catch { /* ignore */ }
  }, []);

  // When user logs out, clear active DB
  useEffect(() => {
    if (!user) {
      setActiveDbState(null);
      localStorage.removeItem(STORAGE_KEY);
    }
  }, [user]);

  const setActiveDb = (db: DatabaseRecord | null) => {
    setActiveDbState(db);
    if (db) localStorage.setItem(STORAGE_KEY, JSON.stringify(db));
    else     localStorage.removeItem(STORAGE_KEY);
  };

  // org_id always comes from the logged-in user — never manually entered
  const orgId = user?.org_id ?? "";

  const ctxValue = useMemo(
    () => ({ orgId, activeDb, setActiveDb }),
    [orgId, activeDb], // eslint-disable-line react-hooks/exhaustive-deps
  );

  return (
    <Ctx.Provider value={ctxValue}>
      {children}
    </Ctx.Provider>
  );
};

export const useApp = () => useContext(Ctx);
