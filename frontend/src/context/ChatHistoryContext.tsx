"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState, ReactNode } from "react";
import { listChats, type ChatConversation } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

interface ChatHistoryCtx {
  convs:      ChatConversation[];
  loading:    boolean;
  refresh:    () => void;
  updateConv: (id: string, title: string) => void;
  removeConv: (id: string) => void;
}

const Ctx = createContext<ChatHistoryCtx>({
  convs: [], loading: false,
  refresh: () => {}, updateConv: () => {}, removeConv: () => {},
});

export function ChatHistoryProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [convs,   setConvs]   = useState<ChatConversation[]>([]);
  const [loading, setLoading] = useState(false);
  const loadedRef = useRef(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listChats();
      if (r.success) setConvs(r.conversations);
    } catch { /* ignore */ }
    setLoading(false);
  }, []);

  // Fetch once when the user logs in; clear on logout
  useEffect(() => {
    if (user) {
      if (!loadedRef.current) {
        loadedRef.current = true;
        refresh();
      }
    } else {
      setConvs([]);
      loadedRef.current = false;
    }
  }, [user, refresh]);

  const updateConv = useCallback((id: string, title: string) => {
    setConvs(prev => prev.map(c => c.conversation_id === id ? { ...c, title } : c));
  }, []);

  const removeConv = useCallback((id: string) => {
    setConvs(prev => prev.filter(c => c.conversation_id !== id));
  }, []);

  return (
    <Ctx.Provider value={{ convs, loading, refresh, updateConv, removeConv }}>
      {children}
    </Ctx.Provider>
  );
}

export const useChatHistory = () => useContext(Ctx);
