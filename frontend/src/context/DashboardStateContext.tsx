"use client";

import React, { createContext, useCallback, useContext, useRef, ReactNode } from "react";
import type { DashboardComponentResult } from "@/lib/types";

export interface DashboardSnapshot {
  dbId:       string;
  components: DashboardComponentResult[];
  title:      string;
}

interface DashboardStateCtx {
  getSnapshot:   (dbId: string) => DashboardSnapshot | undefined;
  saveSnapshot:  (s: DashboardSnapshot) => void;
  clearSnapshot: (dbId?: string) => void;
}

const Ctx = createContext<DashboardStateCtx>({
  getSnapshot:   () => undefined,
  saveSnapshot:  () => {},
  clearSnapshot: () => {},
});

export function DashboardStateProvider({ children }: { children: ReactNode }) {
  // Ref-based map — stable function references, no re-renders on snapshot changes
  const mapRef = useRef(new Map<string, DashboardSnapshot>());

  const getSnapshot   = useCallback((dbId: string) => mapRef.current.get(dbId), []);
  const saveSnapshot  = useCallback((s: DashboardSnapshot) => { mapRef.current.set(s.dbId, s); }, []);
  const clearSnapshot = useCallback((dbId?: string) => {
    if (dbId) mapRef.current.delete(dbId);
    else      mapRef.current.clear();
  }, []);

  return (
    <Ctx.Provider value={{ getSnapshot, saveSnapshot, clearSnapshot }}>
      {children}
    </Ctx.Provider>
  );
}

export const useDashboardState = () => useContext(Ctx);
